# ANNE Hibrit Compute Prototipi

Bu prototip, ANNE’nin basit işleri yerel cihazda; büyük model, eğitim ve yüksek bellek gerektiren işleri Kaggle TPU için hazırlanmış görev paketlerinde çalıştırmasını sağlar.

## Yönlendirme kuralları

`HybridComputeRouter` şu kuralları deterministik olarak uygular:

- Hassas (`SENSITIVE`) işler her zaman yerelde kalır.
- Eğitim, açıkça TPU gereksinimi, 16 GB veya üzeri tahmini bellek ya da 8.000’den fazla token Kaggle TPU hedefine yönlendirilir.
- Diğer işler yerel çalışır.

Bu eşikler başlangıç prototipidir; gerçek cihaz telemetrisi ve benchmark sonuçlarıyla daha sonra ayarlanmalıdır.

## Kaggle akışı

Prototip gerçek bir Kaggle API istemcisi başlatmaz. Bunun yerine redakte edilmiş ve deterministik bir `KaggleJobPackage` üretir. Paket:

1. Hassas token ve sırları redakte eder.
2. Canonical JSON üzerinden `input_sha256` üretir.
3. Aynı görev ve girdiye deterministik `job_id` verir.
4. Kullanıcı tarafından başlatılacak TPU notebook’una aktarılabilir.
5. Dönen sonucu input checksum ile doğrular.

Doğrulanmış Kaggle sonucu dahi otomatik olarak FHM L1’e yazılmaz. Sonuç önce L3/evidence akışından geçirilmeli, çelişki ve provenance kontrolleri tamamlanmalıdır.

## Örnek

```python
from anne.compute import HybridComputeRouter, PrivacyLevel, TaskProfile

profile = TaskProfile(
    task="embed-large-corpus",
    estimated_tokens=120_000,
    estimated_memory_gb=32,
    privacy_level=PrivacyLevel.PUBLIC,
)
router = HybridComputeRouter()
decision = router.route(profile)
package = router.create_kaggle_package(profile, {"documents": ["..."]})
```

Bu sürüm, telefonun veya laptopun ANNE kontrol yüzeyi olarak kalmasını; ağır işlerin ise güvenli görev paketleri üzerinden TPU worker’a devredilmesini hedefler.
