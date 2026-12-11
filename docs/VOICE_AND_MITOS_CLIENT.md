# ANNE Sesli Bilgisayar ve Telefon Prototipi

ANNE’nin bilgisayar prototipi mevcut `HEAR → THINK → SPEAK` akışını kullanır. Sesli soru önce yerel `DecisionLoop` üzerinden değerlendirilir. Soru güncel bilgi, araştırma, kaynak, mevzuat veya karşılaştırma istiyorsa `MitosVoiceThinker`, mevcut bounded `WebResearcher` katmanını çalıştırır.

## Bilgisayarda çalıştırma

Ses bağımlılıklarını kurun:

```bash
pip install -e ".[voice]"
```

Ardından:

```bash
PYTHONPATH=src python -m anne.voice_cli
```

Windows’ta mikrofon ve ses sürücüleri için `PyAudio` kurulumu ayrıca gerekebilir. Ses paketleri kurulmamışsa mevcut Console adapter’larıyla metin tabanlı fallback kullanılabilir.

## Araştırma davranışı

Aşağıdaki türde ifadeler MİTOS web araştırmasına yönlendirilir:

- “2026 GES desteklerini araştır”
- “Bu iki çözümü güncel kaynaklarla karşılaştır”
- “Mevzuatın son durumunu kaynaklarıyla anlat”

MİTOS, `WebResearcher` üzerinden bounded arama yapar ve yanıtın sonunda kaynak URL’lerini verir. Kanıt yoksa sistem kesin cevap üretmek yerine bunu belirtir.

## Telefon

Telefon için güvenli mimari, ANNE çekirdeğini doğrudan telefona kopyalamak yerine şu istemci modelidir:

```text
Telefon mikrofonu
      │
      ▼
ANNE istemcisi / güvenli API
      │
      ├── Basit cevap → yerel veya düşük maliyetli runtime
      └── Araştırma → MİTOS + izinli web sağlayıcıları
```

Bu commit telefon için native uygulama yayınlamaz. Mevcut prototipte telefon istemcisi için gerekli sözleşme `MitosVoiceThinker` ve ses adapter’larından ayrıdır; sonraki adım Android/iOS veya tarayıcı istemcisini aynı API’ye bağlamaktır.

Güvenlik sınırları:

- Telefon isteği otomatik olarak L1 hafızaya mühürlenmez.
- Web kanıtı doğrulanmamış evidence olarak kalır.
- API anahtarları ve kişisel veriler web araştırmasına redakte edilmeden gönderilmemelidir.
- Araştırma başarısızsa ANNE bunu açıkça söylemelidir.
