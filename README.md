# LocalForge IDE

Tamamen Python ve PySide6 ile geliştirilmiş, açık kaynaklı, **yerel yapay zekâ destekli** masaüstü Python IDE'si. İnternet bağlantısı gerektirmez; Ollama, llama.cpp ve OpenAI uyumlu yerel API'lerle çalışır.

## Özellikler

- **4 Panelli Modern Arayüz (Türkçe, Koyu & Açık Tema)**:
  - **Sol Panel (Dosya Gezgini)**: Proje klasörleri, dosya/klasör oluşturma, onaylı silme, anlık dosya arama.
  - **Orta Panel (Kod Editörü)**: Sekmeli düzenleme, Python syntax highlighting, satır numaraları, otomatik girinti, `Ctrl+S` kaydetme.
  - **Sağ Panel (Yapay Zekâ Asistanı)**: Doğal dille görev verme, model değiştirme, düşünme ve token göstergesi, **değişiklik planı önizleme + onaylama + geri alma**, proje bazlı sohbet geçmişi.
  - **Alt Panel (Terminal ve Çıktı)**: `F5` ile aktif Python dosyasını çalıştırma, terminal komutları (tehlikeli komut koruması), işlem geçmişi.
- **Güvenlik ve Yedekleme**:
  - Proje klasörü dışına erişim engellenir (`resolve_safe_path`).
  - AI değişiklikleri doğrudan uygulanmaz; önce plan gösterilir, onay sonrası `.localforge/backups/` altına otomatik yedek alınarak uygulanır.
  - Tek tıkla **"Son Değişikliği Geri Al"** desteği.

## Kurulum ve Çalıştırma

1. Sanal ortam oluşturun ve bağımlılıkları yükleyin:
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. Yerel AI sunucunuzu başlatın (ör. Ollama):
   ```bash
   ollama serve
   ollama pull qwen2.5-coder:7b
   ```

3. LocalForge IDE'yi başlatın:
   ```bash
   python run.py
   ```
