import shutil
import sys

from .base_adapter import BaseThirdPartyAdapter


class SteamlessAdapter(BaseThirdPartyAdapter):
    tool_id = "steamless"
    label = "Steamless"

    def _runtime_compatibility(self, chemin):
        suffix = chemin.suffix.lower()
        if sys.platform != "win32" and suffix == ".dll":
            if shutil.which("dotnet"):
                return "disponible", "dotnet", None
            return "manquant", "dotnet", "Steamless.CLI.dll a été trouvé, mais le runtime dotnet est introuvable."
        if sys.platform != "win32" and suffix == ".exe":
            if shutil.which("wine"):
                return "disponible", "Wine", None
            return "manquant", "Wine", "Steamless.CLI.exe a été trouvé, mais Wine est introuvable."
        return super()._runtime_compatibility(chemin)

    def command_prefix(self):
        if sys.platform == "win32":
            return [self.executable_path]
        if self.executable_path.lower().endswith(".dll"):
            return [shutil.which("dotnet") or "dotnet", self.executable_path]
        if not self.executable_path.lower().endswith(".exe"):
            return [self.executable_path]
        return [shutil.which("wine") or "wine", self.executable_path]

    def build_command(self, staging_directory, arguments=None):
        if not arguments:
            raise ValueError("Steamless exige une cible et ses options explicites.")
        return [*self.command_prefix(), *list(arguments)]
