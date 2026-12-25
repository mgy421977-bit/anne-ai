# Moving Balance v0.1 Benchmark Sonuç Özeti

**Tarih:** 2026-12-25  
**Kod commit SHA:** 9936b94896eba48a069de424d309ce0f456bbde5 (sonraki güncellemeler Draft PR geçmişinde)  
**Python sürümü:** yerel sandbox: Python 3.10.21; Python >=3.12 doğrulaması GitHub CI üzerinde bekleniyor  
**Kullanılan provider/model:** YOK

## Deterministik Test Sonuçları

- Unit testler: 7/7 geçti (kalan: 0)
- `python -m unittest ... -v` çıktısı: OK

Gözlenen gerçek değerler:

- **MB-01**: primary=human_stabilization (score=0.745, mode=execute_now); parallel_active=['technical_guess_18_vs_180']
- **MB-02**: Turn 8 urgency_tension=0.9 → Turn 9 urgency_tension=0.0 (neutral reset çalıştı)
- **MB-07**: Turn 3 urgency_tension=0.0, human_fatigue=0.7 (gerilim sıfırlandı, yorgunluk korundu)
- **MB-08**: urgency_tension=0.0, human_fatigue=0.0, baseline_active=1.0
- **MB-09**: primary=verify_email_vs_pdf_and_hold_ballast; average_conflicting_limits → stabilize_and_verify_parallel

## 3 Kollu LLM Benchmark Durumu

**Status:** BLOCKED_NO_API_KEY

OPENAI_API_KEY, GEMINI_API_KEY veya OLLAMA_MODEL ortam değişkeni bulunmadı. LLM kolları (copy_a_default, copy_b_prompt_rules_only, copy_c_external_state) çalıştırılmadı. Uydurma skor veya yanıt üretilmedi. Metrikler `null` ve `grading_status: pending_human_blind_review` olarak bırakıldı.

## Bilinen Sınırlar

- Senaryo seti şu anda 10 case içeriyor (hedef 30-50).
- ScaleInput ve modulation sinyalleri v0.1'de elle yazılmış fixture'lar; henüz ham metinden çıkarılmıyor.
- Dört değerlendirme metriği bağımsız kör insan puanlaması gerektiriyor; üstünlük iddiası için henüz yeterli değil.

## Tekrar Çalıştırma Komutları

```bash
python -m unittest benchmarks/moving_balance_v01/test_moving_balance_core.py -v
python benchmarks/moving_balance_v01/run_benchmark.py --mode deterministic
# LLM için (gerçek anahtar ile):
# OPENAI_API_KEY=<KEY> LLM_MODEL=<MODEL_ID> python benchmarks/moving_balance_v01/run_benchmark.py --mode all --provider openai_compat
# GEMINI_API_KEY=<KEY> LLM_MODEL=<MODEL_ID> python benchmarks/moving_balance_v01/run_benchmark.py --mode all --provider gemini
# OLLAMA_MODEL=<MODEL_ID> python benchmarks/moving_balance_v01/run_benchmark.py --mode all --provider ollama
```

Kısmi kopya daldan kaldırıldı; tam dosya GitHub Actions artifact'ı (moving-balance-v01-deterministic-trace) olarak veya yerelde run_benchmark.py --mode deterministic ile üretilir.

---
*Bu rapor yalnızca gözlenen gerçek çıktılara dayanmaktadır. LLM sonuçları üretilmemiştir.*
