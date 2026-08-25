from .base_adapter import BaseThirdPartyAdapter
import shutil
import sys


class SteamAutoCrackAdapter(BaseThirdPartyAdapter):
    tool_id = "steamautocrack"
    label = "SteamAutoCrack"

    def _runtime_compatibility(self, chemin):
        if chemin.suffix.lower() == ".exe" and sys.platform != "win32":
            if shutil.which("wine"):
                return "disponible", "Wine", None
            return "manquant", "Wine", "SteamAutoCrack.exe a été trouvé, mais Wine est introuvable."
        return super()._runtime_compatibility(chemin)

    def command_prefix(self):
        if sys.platform == "win32" or not self.executable_path.lower().endswith(".exe"):
            return [self.executable_path]
        return [shutil.which("wine") or "wine", self.executable_path]

    def build_command(self, staging_directory, arguments=None):
        context = arguments or {}
        if isinstance(context, dict):
            app_id = str(context.get("app_id") or "0")
            extra = list(context.get("arguments") or [])
        else:
            app_id, extra = "0", list(context)
        return [*self.command_prefix(), "crack", str(staging_directory), "--appid", app_id, *extra]

    def run(self, staging_directory, arguments=None):
        return super().run(staging_directory, arguments)
