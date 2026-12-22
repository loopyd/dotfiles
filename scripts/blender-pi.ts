import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export default function blenderChat(pi: ExtensionAPI) {
  pi.on("session_start", (_event, ctx) => {
    process.env.BLENDER_PI_SESSION = ctx.sessionManager.getSessionId();
  });
  pi.on("session_shutdown", () => {
    delete process.env.BLENDER_PI_SESSION;
  });
}
