# 贡献指南

感谢你对 ShuangAn（双安）的关注！欢迎提交 Issue、Pull Request 或参与讨论。

## 环境准备

```bash
# 克隆项目
git clone https://github.com/jiangnanboy/shuangan.git
cd shuangan

# 安装开发依赖
pip install -e ".[dev,test,docs,litellm,all]"

# 前端（Web 控制台）
cd web/frontend
npm install
```

## 开发流程

1. Fork 本仓库，在 feature 分支上开发
2. 修改代码后运行测试与静态检查
3. 提交前保证 `make ci` 通过
4. 提交 PR，描述清楚改了什么、为什么改

## 常用命令

```bash
# 框架
pytest tests/unit              # 框架单元测试
ruff check src/ tests/          # 代码风格检查
mypy src/shuangan               # 类型检查

# Web 控制台后端
cd web/backend
pytest tests                    # 后端测试

# Web 控制台前端
cd web/frontend
npm run build                   # 类型检查 + 构建
```

## 提交规范

- 一个 PR 只做一件事
- 新增功能请同步补充测试
- 对外可见的文案、错误消息请保持中文优先（README 需同步英文）
- 涉及框架公开 API 的改动，请同步更新 `README.md` / `CHANGELOG.md` / 相关文档

## 目录结构

```
src/shuangan/        # 框架核心（五层架构）
  agent/             # Agent 运行时、实体解析、提示词
  autonomous/        # 自主预测维护
  connectors/        # 连接器（CMMS / IoT / 文档 / 通信 / 日历 / SQL）
  domain/            # 领域模型与领域服务
  workflows/         # 工作流引擎
  llm/               # LLM 抽象 + 国产大模型注册表
  mcp/               # MCP Server
web/                 # 多租户 Web 控制台（FastAPI + React）
  backend/           # 后端 API
  frontend/          # 前端（React + Ant Design + React Flow）
examples/            # 示例与示例数据
docs/                # 文档
```

## 许可证

本项目基于 Apache License 2.0。提交即表示你同意将贡献的代码按该许可证授权。署名要求见 [README](README.md) 的「开源声明」。
