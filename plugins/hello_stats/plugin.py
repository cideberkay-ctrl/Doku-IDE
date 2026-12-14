"""Sample LocalForge IDE plugin."""

from localforge.core.plugin_manager import LocalForgePlugin, PluginContext


class HelloStatsPlugin(LocalForgePlugin):
    def on_load(self, context: PluginContext) -> None:
        context.log("Proje İstatistikleri eklentisi etkinleştirildi.")

    def on_unload(self, context: PluginContext) -> None:
        context.log("Proje İstatistikleri eklentisi devre dışı bırakıldı.")
