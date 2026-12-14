# LocalForge IDE Eklenti (Plugin) API

`plugins/` klasörü altına yeni bir klasör ekleyerek ana uygulamayı değiştirmeden eklenti geliştirebilirsiniz.

## Klasör Yapısı
```
plugins/
  benim_eklentim/
    plugin.json
    config.json   (isteğe bağlı)
    plugin.py
```

## `plugin.json` Örneği
```json
{
  "id": "benim_eklentim",
  "name": "Benim Eklentim",
  "version": "1.0.0",
  "description": "Kısa açıklama",
  "author": "Geliştirici",
  "entry": "plugin.py"
}
```

## `plugin.py` Örneği
```python
from localforge.core.plugin_manager import LocalForgePlugin, PluginContext

class BenimEklentim(LocalForgePlugin):
    def on_load(self, context: PluginContext) -> None:
        context.log("Benim Eklentim yüklendi!")

    def on_unload(self, context: PluginContext) -> None:
        context.log("Benim Eklentim kapatıldı.")
```
