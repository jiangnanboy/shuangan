import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  Controls,
  MiniMap,
  addEdge,
  applyEdgeChanges,
  applyNodeChanges,
  Handle,
  Position,
  useReactFlow,
  type Connection,
  type Edge,
  type EdgeChange,
  type Node,
  type NodeChange,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Alert,
  App as AntApp,
  Button,
  Card,
  Collapse,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Popconfirm,
  Select,
  Space,
  Tag,
  Typography,
} from "antd";
import {
  ApiError,
  WorkflowDefinition,
  WorkflowInput,
  WorkflowNode,
  WorkflowRunResult,
  WorkflowStep,
  WorkflowTrigger,
  WorkflowTriggerNode,
  createWorkflow,
  deleteWorkflow,
  listWorkflowRuns,
  listWorkflows,
  runWorkflow,
  updateWorkflow,
  workflowNodes,
} from "../api";
import { useI18n } from "../i18n";

const { Text } = Typography;

// ---------------------------------------------------------------------------
// Types & helpers
// ---------------------------------------------------------------------------

interface StepNodeData {
  step: WorkflowStep;
  label: string;
  category: string;
  kind: string;
  isWrite: boolean;
  [key: string]: unknown;
}

type StepFlowNode = Node<StepNodeData>;

const ERROR_POLICIES = [
  { value: "stop", label: "停止（默认）" },
  { value: "skip", label: "跳过并继续" },
  { value: "retry", label: "重试" },
  { value: "notify", label: "通知并继续" },
];

const CATEGORY_LABELS: Record<string, string> = {
  connector: "连接器",
  cmms: "CMMS",
  iot: "IoT 传感器",
  docs: "文档知识库",
  channels: "通信",
  calendar: "日历",
  service: "领域服务",
  llm: "LLM 推理",
  notify: "通知",
};

let _nodeSeq = 0;
function nextNodeId(): string {
  _nodeSeq += 1;
  return `node_${Date.now()}_${_nodeSeq}`;
}

function nextStepName(action: string): string {
  const base = action.split(".").pop() || "step";
  return `${base}_${nextNodeId()}`;
}

function stepFromNode(node: WorkflowNode): WorkflowStep {
  return {
    name: nextStepName(node.action),
    action: node.action,
    description: "",
    prompt: "",
    template: "",
    depends_on: [],
    on_error: "stop",
    retries: 0,
    timeout_seconds: null,
    inputs: {},
    is_write: node.is_write,
    required_inputs: [],
  };
}

function workflowToSteps(nodes: StepFlowNode[], edges: Edge[]): WorkflowStep[] {
  const nameById = new Map(nodes.map((n) => [n.id, n.data.step.name]));
  const byId = new Map(nodes.map((n) => [n.id, n]));

  // 按连线做拓扑排序，让执行顺序跟随画布上的依赖关系（而非节点数组顺序）。
  const indegree = new Map(nodes.map((n) => [n.id, 0]));
  const adjacency = new Map<string, string[]>(nodes.map((n) => [n.id, []]));
  for (const e of edges) {
    if (!byId.has(e.source) || !byId.has(e.target)) continue;
    adjacency.get(e.source)!.push(e.target);
    indegree.set(e.target, (indegree.get(e.target) ?? 0) + 1);
  }
  const queue = nodes.filter((n) => (indegree.get(n.id) ?? 0) === 0).map((n) => n.id);
  const ordered: string[] = [];
  while (queue.length > 0) {
    const id = queue.shift()!;
    ordered.push(id);
    for (const next of adjacency.get(id) ?? []) {
      const d = (indegree.get(next) ?? 1) - 1;
      indegree.set(next, d);
      if (d === 0) queue.push(next);
    }
  }
  // 有环时剩余的节点保持原顺序，避免丢节点。
  const orderedIds = [...ordered, ...nodes.filter((n) => !ordered.includes(n.id)).map((n) => n.id)];

  return orderedIds.map((id) => {
    const n = byId.get(id)!;
    return {
      ...n.data.step,
      depends_on: edges
        .filter((e) => e.target === id)
        .map((e) => nameById.get(e.source) ?? "")
        .filter(Boolean),
    };
  });
}

// ---------------------------------------------------------------------------
// Custom step node
// ---------------------------------------------------------------------------

function StepNode({ data, selected }: NodeProps<StepFlowNode>) {
  return (
    <div
      style={{
        border: selected ? "2px solid #0f62fe" : "1px solid #d0d0d0",
        borderRadius: 6,
        background: "#fff",
        padding: "10px 12px",
        minWidth: 170,
        boxShadow: "0 1px 4px rgba(0,0,0,0.08)",
      }}
    >
      <Handle type="target" position={Position.Left} style={{ background: "#0f62fe" }} />
      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
        <Tag color={data.isWrite ? "orange" : "blue"} style={{ margin: 0, fontSize: 11 }}>
          {CATEGORY_LABELS[data.category] ?? data.category}
        </Tag>
      </div>
      <div style={{ fontWeight: 600, fontSize: 13, marginTop: 4 }}>{data.label}</div>
      <div style={{ fontSize: 11, color: "#8d8d8d", marginTop: 2, wordBreak: "break-all" }}>
        {data.step.action}
      </div>
      <div style={{ fontSize: 11, color: "#525252", marginTop: 2 }}>
        {data.step.name}
      </div>
      <Handle type="source" position={Position.Right} style={{ background: "#0f62fe" }} />
    </div>
  );
}

const nodeTypes = { stepNode: StepNode };

// ---------------------------------------------------------------------------
// Flow canvas (inside ReactFlowProvider so screenToFlowPosition is available)
// ---------------------------------------------------------------------------

function FlowCanvas({
  nodes,
  edges,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onNodeClick,
  canConfigure,
  onAddNode,
}: {
  nodes: StepFlowNode[];
  edges: Edge[];
  onNodesChange: (changes: NodeChange[]) => void;
  onEdgesChange: (changes: EdgeChange[]) => void;
  onConnect: (conn: Connection) => void;
  onNodeClick: (nodeId: string) => void;
  canConfigure: boolean;
  onAddNode: (node: WorkflowNode, position: { x: number; y: number }) => void;
}) {
  const { screenToFlowPosition } = useReactFlow();

  const onDrop = useCallback(
    (event: React.DragEvent) => {
      event.preventDefault();
      const raw = event.dataTransfer.getData("application/shuangan-node");
      if (!raw) return;
      try {
        const node: WorkflowNode = JSON.parse(raw);
        const position = screenToFlowPosition({ x: event.clientX, y: event.clientY });
        onAddNode(node, position);
      } catch {
        /* malformed drop payload */
      }
    },
    [screenToFlowPosition, onAddNode],
  );

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onConnect={onConnect}
      onDrop={onDrop}
      onDragOver={(e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = canConfigure ? "move" : "none";
      }}
      onNodeClick={(_, n) => onNodeClick(n.id)}
      fitView
      deleteKeyCode={canConfigure ? ["Backspace", "Delete"] : null}
    >
      <Background />
      <Controls />
      <MiniMap />
    </ReactFlow>
  );
}

// ---------------------------------------------------------------------------
// Property panel
// ---------------------------------------------------------------------------

function PropertyPanel({
  node,
  onClose,
  onChange,
}: {
  node: StepFlowNode;
  onClose: () => void;
  onChange: (nodeId: string, patch: Partial<WorkflowStep>) => void;
}) {
  const step = node.data.step;
  const set = (patch: Partial<WorkflowStep>) => onChange(node.id, patch);

  return (
    <div style={{ padding: 12, overflow: "auto", height: "100%" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <Text strong>{node.data.label}</Text>
        <Button size="small" type="text" onClick={onClose}>关闭</Button>
      </div>
      <Form layout="vertical" size="small">
        <Form.Item label="步骤名称">
          <Input value={step.name} onChange={(e) => set({ name: e.target.value })} />
        </Form.Item>
        <Form.Item label="动作（action）">
          <Input value={step.action} disabled />
        </Form.Item>
        <Form.Item label="失败策略">
          <Select
            value={step.on_error}
            onChange={(v) => set({ on_error: v as WorkflowStep["on_error"] })}
            options={ERROR_POLICIES}
          />
        </Form.Item>
        {step.on_error === "retry" && (
          <Form.Item label="重试次数">
            <InputNumber min={0} max={10} value={step.retries} onChange={(v) => set({ retries: v ?? 0 })} />
          </Form.Item>
        )}
        <Form.Item label="超时（秒，可选）">
          <InputNumber
            min={0.1}
            value={step.timeout_seconds ?? undefined}
            onChange={(v) => set({ timeout_seconds: v ?? null })}
            placeholder="不设"
            style={{ width: "100%" }}
          />
        </Form.Item>
        <Form.Item label="描述">
          <Input.TextArea
            rows={2}
            value={step.description}
            onChange={(e) => set({ description: e.target.value })}
          />
        </Form.Item>
        {(node.data.kind === "llm" || step.action === "agent.reason") && (
          <Form.Item label="LLM 提示词（prompt，可用 {步骤名} 引用上游输出）">
            <Input.TextArea rows={4} value={step.prompt} onChange={(e) => set({ prompt: e.target.value })} />
          </Form.Item>
        )}
        {(node.data.kind === "notify" || step.action === "channels.send_message") && (
          <Form.Item label="通知模板（template，可用 {步骤名} 引用上游输出）">
            <Input.TextArea rows={4} value={step.template} onChange={(e) => set({ template: e.target.value })} />
          </Form.Item>
        )}
        <Form.Item label="输入参数（inputs，键值对）">
          <KeyValueEditor
            value={step.inputs}
            onChange={(inputs) => set({ inputs })}
          />
        </Form.Item>
      </Form>
    </div>
  );
}

function KeyValueEditor({
  value,
  onChange,
}: {
  value: Record<string, unknown>;
  onChange: (v: Record<string, unknown>) => void;
}) {
  const entries = Object.entries(value);
  const update = (k: string, v: string) => {
    const next = { ...value };
    if (v === "") delete next[k];
    else next[k] = v;
    onChange(next);
  };
  const add = () => onChange({ ...value, [`key_${Object.keys(value).length + 1}`]: "" });

  return (
    <div>
      {entries.map(([k, v]) => (
        <Space key={k} style={{ display: "flex", marginBottom: 6 }} align="start">
          <Input
            size="small"
            value={k}
            style={{ width: 120 }}
            onChange={(e) => {
              const old = value[k];
              const next = { ...value };
              delete next[k];
              next[e.target.value] = old;
              onChange(next);
            }}
          />
          <Input
            size="small"
            value={String(v ?? "")}
            style={{ width: 180 }}
            placeholder="值（可用 {trigger.xxx} 或 {步骤名}）"
            onChange={(e) => update(k, e.target.value)}
          />
        </Space>
      ))}
      <Button size="small" type="dashed" onClick={add} block>
        添加参数
      </Button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Trigger filter editor
// ---------------------------------------------------------------------------

function TriggerFilterEditor({
  type,
  filter,
  disabled,
  onChange,
}: {
  type: WorkflowTrigger["type"];
  filter: Record<string, unknown>;
  disabled: boolean;
  onChange: (filter: Record<string, unknown>) => void;
}) {
  const set = (patch: Record<string, unknown>) => onChange({ ...filter, ...patch });

  if (type === "schedule") {
    return (
      <Form layout="inline" size="small">
        <Form.Item label="运行间隔（秒）">
          <InputNumber
            min={1}
            disabled={disabled}
            value={Number(filter.interval_seconds) || undefined}
            onChange={(v) => set({ interval_seconds: v ?? undefined })}
            placeholder="如 3600 = 每小时"
          />
        </Form.Item>
        <Text type="secondary" style={{ fontSize: 12 }}>
          工作流将按此间隔自动运行
        </Text>
      </Form>
    );
  }

  if (type === "condition") {
    return (
      <Form layout="inline" size="small">
        <Form.Item label="检查间隔（秒）">
          <InputNumber
            min={1}
            disabled={disabled}
            value={Number(filter.check_interval_seconds) || undefined}
            onChange={(v) => set({ check_interval_seconds: v ?? undefined })}
            placeholder="如 300"
          />
        </Form.Item>
        <Form.Item label="触发条件">
          <Select
            disabled={disabled}
            style={{ width: 200 }}
            value={(filter.condition_kind as string) || undefined}
            onChange={(v) => set({ condition_kind: v })}
            placeholder="选择条件"
            options={[
              { value: "any_critical_asset", label: "存在关键设备（A 级）" },
              { value: "any_open_work_order", label: "存在未关闭工单" },
            ]}
          />
        </Form.Item>
      </Form>
    );
  }

  if (type === "alarm") {
    return (
      <Form layout="inline" size="small">
        <Form.Item label="检查间隔（秒）">
          <InputNumber
            min={1}
            disabled={disabled}
            value={Number(filter.check_interval_seconds) || undefined}
            onChange={(v) => set({ check_interval_seconds: v ?? undefined })}
            placeholder="如 60"
          />
        </Form.Item>
        <Form.Item label="监控设备 ID">
          <Select
            mode="tags"
            disabled={disabled}
            style={{ minWidth: 180 }}
            value={(filter.asset_ids as string[]) || []}
            onChange={(v) => set({ asset_ids: v })}
            placeholder="如 P-201，回车添加"
          />
        </Form.Item>
        <Form.Item label="参数">
          <Input
            disabled={disabled}
            style={{ width: 160 }}
            value={(filter.parameter as string) || ""}
            onChange={(e) => set({ parameter: e.target.value })}
            placeholder="如 vibration_velocity_mm_s"
          />
        </Form.Item>
        <Form.Item label="阈值">
          <InputNumber
            disabled={disabled}
            value={Number(filter.threshold) || undefined}
            onChange={(v) => set({ threshold: v ?? undefined })}
          />
        </Form.Item>
        <Form.Item label="条件">
          <Select
            disabled={disabled}
            style={{ width: 80 }}
            value={(filter.operator as string) || ">"}
            onChange={(v) => set({ operator: v })}
            options={[
              { value: ">", label: ">" },
              { value: ">=", label: ">=" },
              { value: "<", label: "<" },
              { value: "<=", label: "<=" },
              { value: "==", label: "==" },
            ]}
          />
        </Form.Item>
      </Form>
    );
  }

  return null;
}

// ---------------------------------------------------------------------------
// Main view
// ---------------------------------------------------------------------------

export default function WorkflowView({
  token,
  orgId,
  canWrite,
  canConfigure,
}: {
  token: string;
  orgId: string;
  canWrite: boolean;
  canConfigure: boolean;
}) {
  const { t } = useI18n();
  const { message } = AntApp.useApp();

  const [catalog, setCatalog] = useState<{ triggers: WorkflowTriggerNode[]; nodes: WorkflowNode[] }>({ triggers: [], nodes: [] });
  const [workflows, setWorkflows] = useState<WorkflowDefinition[]>([]);
  const [currentId, setCurrentId] = useState<string>("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [trigger, setTrigger] = useState<WorkflowTrigger>({ type: "manual", filter: {} });
  const [nodes, setNodes] = useState<StepFlowNode[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [runs, setRuns] = useState<WorkflowRunResult[]>([]);
  const [runsOpen, setRunsOpen] = useState(false);
  const [lastRun, setLastRun] = useState<WorkflowRunResult | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  const loadCatalog = useCallback(async () => {
    try {
      setCatalog(await workflowNodes(token, orgId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }, [token, orgId]);

  const loadList = useCallback(async () => {
    try {
      setWorkflows(await listWorkflows(token, orgId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }, [token, orgId]);

  useEffect(() => {
    if (orgId) {
      void loadCatalog();
      void loadList();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId],
  );

  const groupedNodes = useMemo(() => {
    const groups = new Map<string, WorkflowNode[]>();
    for (const n of catalog.nodes) {
      const key = n.category;
      const list = groups.get(key) ?? [];
      list.push(n);
      groups.set(key, list);
    }
    return [...groups.entries()];
  }, [catalog.nodes]);

  const openWorkflow = (wf: WorkflowDefinition) => {
    setCurrentId(wf.id);
    setName(wf.name);
    setDescription(wf.description);
    setTrigger({ type: wf.trigger_type, filter: wf.trigger_filter });
    const wfNodes: StepFlowNode[] = wf.steps.map((s, i) => ({
      id: nextNodeId(),
      type: "stepNode",
      position: { x: 60 + (i % 3) * 240, y: 60 + Math.floor(i / 3) * 160 },
      data: {
        step: { ...s, depends_on: [] },
        label: catalog.nodes.find((n) => n.action === s.action)?.label ?? s.action,
        category: catalog.nodes.find((n) => n.action === s.action)?.category ?? "connector",
        kind: catalog.nodes.find((n) => n.action === s.action)?.kind ?? "connector",
        isWrite: s.is_write ?? false,
      },
    }));
    setNodes(wfNodes);
    const idByName = new Map(wfNodes.map((n) => [n.data.step.name, n.id]));
    setEdges(
      wf.steps.flatMap((s) =>
        (s.depends_on ?? []).map((dep) => ({
          id: `${idByName.get(dep) ?? dep}-${idByName.get(s.name) ?? s.name}`,
          source: idByName.get(dep) ?? dep,
          target: idByName.get(s.name) ?? s.name,
        })),
      ).filter((e) => e.source && e.target),
    );
    setSelectedNodeId(null);
    setLastRun(null);
  };

  const newWorkflow = () => {
    setCurrentId("");
    setName("新工作流");
    setDescription("");
    setTrigger({ type: "manual", filter: {} });
    setNodes([]);
    setEdges([]);
    setSelectedNodeId(null);
    setLastRun(null);
  };

  const loadExample = () => {
    const defs = [
      { action: "cmms.read_assets", label: "读取设备台账", category: "cmms", kind: "connector", isWrite: false },
      { action: "failure_analyzer.diagnose", label: "故障诊断", category: "service", kind: "service", isWrite: false },
      { action: "work_order_factory.create", label: "生成工单", category: "service", kind: "service", isWrite: true },
      { action: "channels.send_message", label: "发送通知", category: "notify", kind: "notify", isWrite: true },
    ];
    const ids = defs.map(() => nextNodeId());
    const flowNodes: StepFlowNode[] = defs.map((d, i) => ({
      id: ids[i],
      type: "stepNode",
      position: { x: 40 + i * 260, y: 120 },
      data: {
        step: {
          name: d.action.split(".").pop() ?? "step",
          action: d.action,
          description: "",
          prompt: "",
          template: "",
          depends_on: [],
          on_error: "stop",
          retries: 0,
          timeout_seconds: null,
          inputs: {},
          is_write: d.isWrite,
          required_inputs: [],
        },
        label: d.label,
        category: d.category,
        kind: d.kind,
        isWrite: d.isWrite,
      },
    }));
    setCurrentId("");
    setName("示例：设备诊断流程");
    setDescription("演示：读取设备 → 故障诊断 → 生成工单 → 发送通知（保存后可运行）");
    setTrigger({ type: "manual", filter: {} });
    setNodes(flowNodes);
    setEdges(defs.slice(0, -1).map((_, i) => ({ id: `ex_e_${i}`, source: ids[i], target: ids[i + 1] })));
    setSelectedNodeId(null);
    setLastRun(null);
    message.info("已加载示例，点「保存」后可「运行」");
  };

  const onNodesChange = useCallback(
    (changes: NodeChange[]) => setNodes((nds) => applyNodeChanges(changes, nds) as StepFlowNode[]),
    [],
  );
  const onEdgesChange = useCallback(
    (changes: EdgeChange[]) => setEdges((eds) => applyEdgeChanges(changes, eds)),
    [],
  );
  const onConnect = useCallback(
    (conn: Connection) => setEdges((eds) => addEdge(conn, eds)),
    [],
  );

  const addNode = useCallback((node: WorkflowNode, position: { x: number; y: number }) => {
    const flowNode: StepFlowNode = {
      id: nextNodeId(),
      type: "stepNode",
      position,
      data: {
        step: stepFromNode(node),
        label: node.label,
        category: node.category,
        kind: node.kind,
        isWrite: node.is_write,
      },
    };
    setNodes((nds) => [...nds, flowNode]);
  }, []);

  const onDragStart = (event: React.DragEvent, node: WorkflowNode) => {
    event.dataTransfer.setData("application/shuangan-node", JSON.stringify(node));
    event.dataTransfer.effectAllowed = "move";
  };

  const updateStep = (nodeId: string, patch: Partial<WorkflowStep>) => {
    setNodes((nds) =>
      nds.map((n) => (n.id === nodeId ? { ...n, data: { ...n.data, step: { ...n.data.step, ...patch } } } : n)),
    );
  };

  const payload = (): WorkflowInput => ({
    name,
    description,
    trigger,
    steps: workflowToSteps(nodes, edges),
    enabled: true,
  });

  const save = async () => {
    if (!canConfigure || busy) return;
    if (!name.trim()) {
      setError("请填写工作流名称");
      return;
    }
    if (nodes.length === 0) {
      setError("请至少拖入一个步骤");
      return;
    }
    setBusy(true);
    setError("");
    try {
      if (currentId) {
        await updateWorkflow(token, orgId, currentId, payload());
        message.success("已保存");
      } else {
        const created = await createWorkflow(token, orgId, payload());
        setCurrentId(created.id);
        message.success("已创建并保存");
      }
      await loadList();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const run = async () => {
    if (!canWrite || busy) return;
    if (!currentId) {
      setError("请先保存工作流，再运行");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await runWorkflow(token, orgId, currentId, {});
      setLastRun(result);
      message[result.status === "success" ? "success" : "warning"](
        result.status === "success" ? "运行成功" : "运行失败，详见结果",
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const openRuns = async () => {
    if (!currentId) return;
    try {
      setRuns(await listWorkflowRuns(token, orgId, currentId));
      setRunsOpen(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  const removeWorkflow = async (id: string) => {
    if (!canConfigure) return;
    try {
      await deleteWorkflow(token, orgId, id);
      message.success("已删除");
      await loadList();
      if (id === currentId) newWorkflow();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  return (
    <div style={{ display: "flex", height: "calc(100vh - 120px)", gap: 12 }}>
      {/* left: workflow list */}
      <Card size="small" title={t("工作流")} style={{ width: 240, flexShrink: 0, borderRadius: 4 }}>
        <Button type="primary" block size="small" disabled={!canConfigure} onClick={newWorkflow} style={{ marginBottom: 8 }}>
          + 新建工作流
        </Button>
        <Button block size="small" disabled={!canConfigure} onClick={loadExample} style={{ marginBottom: 8 }}>
          加载示例
        </Button>
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 8 }}
          message="① 拖节点到画布 ② 连线 ③ 点节点配参数 ④ 保存并运行"
        />
        <List
          size="small"
          dataSource={workflows}
          renderItem={(wf) => (
            <List.Item
              onClick={() => openWorkflow(wf)}
              style={{ cursor: "pointer", background: wf.id === currentId ? "#e8f1ff" : undefined, borderRadius: 4, padding: "6px 8px" }}
              actions={
                canConfigure
                  ? [
                      <Popconfirm key="del" title="删除该工作流？" onConfirm={() => removeWorkflow(wf.id)}>
                        <Button type="text" size="small" danger>删</Button>
                      </Popconfirm>,
                    ]
                  : []
              }
            >
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {wf.name}
                </div>
                <div style={{ fontSize: 11, color: "#8d8d8d" }}>
                  {wf.trigger_type} · {wf.steps.length} 步骤
                </div>
              </div>
            </List.Item>
          )}
        />
      </Card>

      {/* middle: canvas */}
      <div ref={wrapRef} style={{ flex: 1, display: "flex", flexDirection: "column", gap: 8, minWidth: 0 }}>
        <Card size="small" style={{ borderRadius: 4 }}>
          <Space wrap>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              style={{ width: 220 }}
              placeholder="工作流名称"
              disabled={!canConfigure}
            />
            <Input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              style={{ width: 260 }}
              placeholder="描述（可选）"
              disabled={!canConfigure}
            />
            <Select
              value={trigger.type}
              onChange={(v) => setTrigger({ type: v as WorkflowTrigger["type"], filter: trigger.filter })}
              disabled={!canConfigure}
              style={{ width: 140 }}
              options={catalog.triggers.map((tr) => ({ value: tr.value, label: tr.label }))}
            />
            <Button type="primary" loading={busy} disabled={!canConfigure} onClick={() => void save()}>
              保存
            </Button>
            <Button disabled={!canWrite || !currentId} onClick={() => void run()}>
              运行
            </Button>
            <Button disabled={!currentId} onClick={() => void openRuns()}>
              运行历史
            </Button>
          </Space>
          {trigger.type !== "manual" && (
            <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px dashed #e0e0e0" }}>
              <TriggerFilterEditor
                type={trigger.type}
                filter={trigger.filter}
                disabled={!canConfigure}
                onChange={(filter) => setTrigger({ type: trigger.type, filter })}
              />
            </div>
          )}
        </Card>

        <div style={{ flex: 1, display: "flex", gap: 8, minHeight: 0 }}>
          {/* palette */}
          <Card size="small" title="节点" style={{ width: 200, flexShrink: 0, overflow: "auto", borderRadius: 4 }}>
            <Collapse
              size="small"
              defaultActiveKey={groupedNodes.map(([k]) => k)}
              items={groupedNodes.map(([category, items]) => ({
                key: category,
                label: CATEGORY_LABELS[category] ?? category,
                children: (
                  <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                    {items.map((n) => (
                      <div
                        key={n.action}
                        draggable={canConfigure}
                        onDragStart={(e) => onDragStart(e, n)}
                        title={n.description}
                        style={{
                          border: "1px dashed #d0d0d0",
                          borderRadius: 4,
                          padding: "6px 8px",
                          fontSize: 12,
                          cursor: canConfigure ? "grab" : "not-allowed",
                          background: "#fafafa",
                        }}
                      >
                        {n.label}
                      </div>
                    ))}
                  </div>
                ),
              }))}
            />
          </Card>

          {/* flow canvas */}
          <div style={{ flex: 1, minWidth: 0, border: "1px solid #e0e0e0", borderRadius: 4, background: "#fff", position: "relative" }}>
            {error && <Alert type="error" showIcon closable message={error} onClose={() => setError("")} />}
            <ReactFlowProvider>
              <FlowCanvas
                nodes={nodes}
                edges={edges}
                onNodesChange={onNodesChange}
                onEdgesChange={onEdgesChange}
                onConnect={onConnect}
                onNodeClick={setSelectedNodeId}
                canConfigure={canConfigure}
                onAddNode={addNode}
              />
            </ReactFlowProvider>
            {nodes.length === 0 && (
              <div style={{ position: "absolute", inset: 0, pointerEvents: "none", display: "flex", alignItems: "center", justifyContent: "center" }}>
                <Empty description="从左侧「节点」面板拖入步骤，或点「加载示例」" />
              </div>
            )}
          </div>

          {/* right: property panel */}
          {selectedNode && (
            <Card size="small" title="步骤属性" style={{ width: 320, flexShrink: 0, overflow: "auto", borderRadius: 4 }}>
              <PropertyPanel
                node={selectedNode}
                onClose={() => setSelectedNodeId(null)}
                onChange={updateStep}
              />
            </Card>
          )}
        </div>

        {/* last run result */}
        {lastRun && (
          <Card size="small" title="最近一次运行" style={{ borderRadius: 4 }}>
            <Descriptions size="small" column={3}>
              <Descriptions.Item label="状态">
                <Tag color={lastRun.status === "success" ? "success" : "error"}>{lastRun.status}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="耗时">{lastRun.result.duration_ms?.toFixed(0)} ms</Descriptions.Item>
              <Descriptions.Item label="步骤数">{lastRun.result.steps?.length ?? 0}</Descriptions.Item>
            </Descriptions>
            {lastRun.error && <Alert type="error" message={lastRun.error} style={{ marginTop: 8 }} />}
            <List
              size="small"
              dataSource={lastRun.result.steps ?? []}
              renderItem={(s) => (
                <List.Item>
                  <Space>
                    <Tag color={s.success ? "success" : s.skipped ? "default" : "error"}>
                      {s.success ? "成功" : s.skipped ? "跳过" : "失败"}
                    </Tag>
                    <Text>{s.name}</Text>
                    <Text type="secondary">{s.duration_ms?.toFixed(0)} ms</Text>
                    {s.error && <Text type="danger">{s.error}</Text>}
                  </Space>
                </List.Item>
              )}
            />
          </Card>
        )}
      </div>

      {/* runs history drawer */}
      <Drawer title="运行历史" width={560} open={runsOpen} onClose={() => setRunsOpen(false)}>
        <List
          dataSource={runs}
          renderItem={(r) => (
            <List.Item>
              <List.Item.Meta
                title={
                  <Space>
                    <Tag color={r.status === "success" ? "success" : "error"}>{r.status}</Tag>
                    <Text>{new Date(r.created_at).toLocaleString()}</Text>
                  </Space>
                }
                description={
                  <div>
                    <div>耗时 {r.result.duration_ms?.toFixed(0)} ms</div>
                    {r.error && <Text type="danger">{r.error}</Text>}
                  </div>
                }
              />
            </List.Item>
          )}
        />
      </Drawer>
    </div>
  );
}
