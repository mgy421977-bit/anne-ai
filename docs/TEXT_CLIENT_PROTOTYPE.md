# ANNE Yazılı Prototip

Bu prototipte ses katmanı kullanılmaz. ANNE, bilgisayarda terminal üzerinden yazılı sohbet eder; gelecekte telefon uygulaması aynı `MitosTextThinker` sözleşmesine bağlanabilir.

## Çalıştırma

```bash
pip install -e ".[research]"
PYTHONPATH=src python -m anne.text_cli
```

## Yönlendirme

- Basit sorular: mevcut yerel `DecisionLoop` ve `ResponseComposer`.
- Güncel bilgi, araştırma, kaynak, mevzuat ve karşılaştırma soruları: önce kullanıcı onayı, ardından MİTOS’un bounded `WebResearcher` akışı.
- `Öğren` komutu konu bağımsızdır; matematik, fizik, mühendislik, ekonomi veya başka bir konu aynı araştırma sözleşmesini kullanır.
- Araştırma yanıtı: kanıt metni ve en fazla üç kaynak URL’si.
- Kanıt yetersizse: kesin cevap yerine belirsizlik mesajı.
- Kanıtlı araştırma sonucu yerel SQLite içindeki FHM L3 katmanına kaydedilir.

İlk yazılı oturumda ANNE, basit bir selamlaşmada bile internet araştırması tercihini sorar:

```text
ANNE > Bu soru güncel veya detaylı MİTOS araştırması gerektiriyor. İzinli web araştırmasını başlatmamı onaylıyor musunuz?
SEN (onay) > evet
ANNE > Merhaba. (veya sorunun yerel yanıtı)
```

Onay, yerel `anne_preferences.json` dosyasına kaydedilir. Sonraki sorularda ANNE tekrar sormaz; basit soruları yerelde yanıtlar, araştırma gerektirenleri MİTOS’a gönderir. `evet`, `e`, `yes`, `onayla` veya `onaylıyorum` dışında bir yanıt verilirse internet araştırması izni verilmez.

## Öğren modu

Örnek:

```text
SEN > Matematikte kaos teorisini öğren.
ANNE > Bu istek konu hakkındaki kapsamlı literatür araştırmasını gerektiriyor. MİTOS’un izinli internet araştırmasını başlatmamı onaylıyor musunuz?
SEN (onay) > evet
```

Bu mod başlangıçtan araştırma anına kadar erişilebilen güncel kaynakları taramayı hedefler; sonuçlar kaynak, erişim zamanı ve kanıt olarak işlenir. Hiçbir arama sistemi “dünyadaki tüm literatürü ve son saniyeyi” eksiksiz garanti edemez. Bu nedenle ANNE kapsamı, kullanılan kaynakları ve belirsizlikleri açıkça belirtmelidir.

Web araştırması ANNE’nin hafıza katmanına otomatik L1 kayıt yazmaz. Bulgular, mevcut evidence ve doğrulama akışlarından geçirilmeden kalıcı gerçek olarak mühürlenmemelidir.

## Telefon hazırlığı

Telefon için native arayüz henüz bu prototipin parçası değildir. Mobil uygulama veya web istemcisi, terminal yerine şu tek metin sözleşmesine bağlanmalıdır:

```python
response = thinker.respond(user_text)
# response.text, response.researched, response.sources
```

Bu sayede bilgisayar ve telefon aynı yönlendirme, kaynak ve belirsizlik davranışını kullanır.
