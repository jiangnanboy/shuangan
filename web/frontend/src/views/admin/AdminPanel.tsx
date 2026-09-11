/* Administration section is rendered directly by Console.tsx (sidebar-driven
 * navigation). This module is kept as a compatibility barrel for any code that
 * still imports the legacy tabbed panel. */
export { default as MembersPanel } from "./MembersPanel";
export { default as ConnectorsPanel } from "./ConnectorsPanel";
export { default as LLMPanel } from "./LLMPanel";
export { default as MonitorPanel } from "./MonitorPanel";
