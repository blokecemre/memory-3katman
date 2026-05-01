---
name: memory-3katman
description: |
  Genel amaçlı 3-katmanlı Pinecone semantik hafıza sistemi. Tarım dışındaki TÜM domain'ler
  (akademik, eğitim, yazılım, kişisel, genel) için kalıcı bilgi, oturum özetleri ve stratejik
  kararlar burada saklanır. multilingual-e5-large embedding ile Türkçe semantik arama.
  Index: ibrahim-3katman (tarım skill'inin ibrahim-memory'sinden tamamen ayrı).

  3 KATMAN:
  - wrapup    → oturum özetleri (append-only, asla silinmez, sadece arşivlenir)
  - knowledge → kalıcı bilgi: profil, prosedür, gerçek (upsert: aynı id üzerine yaz)
  - strategy  → kararlar/yaklaşımlar (supersede: eski superseded_by ile saklanır, audit trail)

  OTOMATIKLIK:
  - Wrapup    → /wrapup skill'i bittiğinde OTOMATIK push (ham ozet → damitilmis 200-500 kelime)
  - Knowledge → YARI-OTOMATIK: skill çıktılarından insight çıkar + manuel /hatirla
  - Strategy  → MANUEL onaylı: kullanıcı "bunu kalıcılaştır" derse, retrospektif sonrası

  Bu skill'i şu durumlarda MUTLAKA kullan:
  "hatirla", "ne biliyorduk", "geçmişte ne yaptık", "hafızadan ara", "memory ara",
  "öğrendiklerimiz", "geçmiş ders", "memory push", "memory query", "kaydet",
  "hafızaya al", "öğren bunu", "unutma", "/memory", "stratejik karar", "supersede",
  "wrapup pinecone", "knowledge base", "kalıcı not", "kalıcı karar"
  dendiğinde veya kullanıcı geçmiş bir oturum/karar/bilgi hakkında soru sorduğunda —
  açıkça istemese bile tetikle.

  Otomatik tetikleme:
  - Akademik/eğitim/yazılım sorgusu öncesi: ilgili namespace'lerden context çek
  - /wrapup sonrası: oturum özeti otomatik wrapup namespace'e gider
  - Skill öğrenmeleri (örn: hakem raporu dersi, öğrenci profil güncellemesi): knowledge

  SCOPE: Tarım/fındık verileri burada DEĞİL — onlar için memory-pinecone (ibrahim-memory).
  Tarım sorgularında bu skill tetiklenmez, mutual exclusion.
allowed-tools: Read, Write, Bash, Grep, Glob
---

# Memory 3-Katman — Genel Hafıza Sistemi

> "Sistem öğrendikçe hatırlar, hatırladıkça doğru kararı verir."
>
> Index: `ibrahim-3katman` (1024 dim, multilingual-e5-large) · Region: `aws/us-east-1`
> Config: `~/.claude/memory/pinecone_config_3katman.json`
> CLI: `~/.claude/skills/memory-3katman/scripts/memory.py`

---

## 1. SCOPE — KESİN KAPSAM KURALI

**DAHIL** (bu skill yöneten):
- `akademik` — dergi, makale, hakem dersleri, atif sistemleri, alan stilleri
- `egitim` — öğrenci profilleri, LGS analizleri, kazanım haritaları, MEB güncellemeleri
- `yazilim` — proje kararları, skill öğrenmeleri, mimari tercihler
- `kisisel` — Bloke, telegram, kişisel preferenslar, alışkanlıklar
- `genel` — domain'a girmeyen genel öğrenmeler

**DAHIL DEĞIL** (memory-pinecone'a gider):
- Tarım/fındık/BKU/zararlı/hastalık/sebze/bahçe — `ibrahim-memory` index'i

Bir push yapmadan önce domain'i belirle. Şüpheli durumda kullanıcıya sor.

---

## 2. KATMAN MİMARİSİ

| Katman | Ne saklar | Yazım modu | Yaşam | Tetikleyici |
|--------|-----------|------------|-------|-------------|
| **wrapup** | Oturum özetleri (200-500 kelime damıtılmış) | append-only | Sonsuz; 6 ay sonra `archive` ile soft-arşivle | `/wrapup` çıktısı sonrası **OTOMATIK** |
| **knowledge** | Profil, gerçek, prosedür, kalıcı not | upsert (aynı text → aynı id üzerine yazar) | Kalıcı; outdated olunca güncelle | **YARI-OTOMATIK**: skill insight'ları + `/hatirla` |
| **strategy** | Karar, yaklaşım, "şöyle yaparız" kuralı | supersede (eski `superseded_by` ile saklanır) | Versiyonlu; eski silinmez audit için | **MANUEL onaylı**: kullanıcı kalıcılaştırmayı isterse |

### Yazım Davranışı Detayı

- **append-only (wrapup):** `delete` çağrısı engellenir; ihtiyaç olursa `archive` (metadata `active=False`).
- **upsert (knowledge):** Push içeriği aynı (md5 hash aynı) ise aynı id üretilir, üzerine yazar. Farklı içerikse yeni id.
- **supersede (strategy):**
  - Yeni push `--supersedes ESKI_ID` ile gönderilir
  - Eski record `vectors/update` ile metadata'da `active=False`, `superseded_by=YENI_ID`, `superseded_at=NOW` alır
  - Default sorgularda `active=False` filtreli — eski görünmez
  - `--include-superseded` ile audit trail görünür

---

## 3. METADATA ŞEMASI

Her record şu metadata'ya sahiptir (push sırasında doldurulur):

```json
{
  "namespace": "wrapup|knowledge|strategy",
  "domain": "akademik|egitim|yazilim|kisisel|genel",
  "date": "2026-05-01",
  "created_at": "2026-05-01T16:12:27",
  "tags": ["session", "v3.1"],
  "source": "session-2026-05-01",
  "confidence": "high|medium|low",
  "private": false,
  "active": true,
  "supersedes": "strategy-...",
  "superseded_by": "strategy-...",
  "superseded_at": "2026-05-01T16:14:49"
}
```

`private=true` olanlar default sorgularda gizlenir (kullanıcı verisi koruma). `--include-private` ile görünür.

---

## 4. KOMUTLAR — Hızlı Referans

```bash
M=~/.claude/skills/memory-3katman/scripts/memory.py

# WRAPUP — oturum özeti (otomatik, /wrapup sonrası)
python3 $M push wrapup "Bugünün özeti: ..." --domain genel --tags "session" --source "session-2026-05-01"

# KNOWLEDGE — kalıcı bilgi (yarı-otomatik)
python3 $M push knowledge "Eda Dilhan 8-A sınıfı, LGS hedefli, matematik %72" --domain egitim --tags "ogrenci,eda" --confidence high

# STRATEGY — yeni karar (manuel onaylı, ilk kez)
python3 $M push strategy "Akademik yazımda v7.1 kaynak entegrasyon uygulanır" --domain akademik --allow-new-strategy --tags "v7.1"

# STRATEGY — supersede (eskisini superseded_by ile işaretler)
python3 $M push strategy "v8.0 yeni karar..." --domain akademik --supersedes strategy-eski-id --allow-new-strategy
# Veya kısayol:
python3 $M supersede strategy-eski-id "v8.0 yeni karar..." --domain akademik

# QUERY — semantik arama
python3 $M query knowledge "Eda profili" --domain egitim --top-k 5
python3 $M query all "kaynak entegrasyon"                    # tüm namespace'ler
python3 $M query strategy "akademik karar" --include-superseded   # audit trail

# LIST — namespace içeriği
python3 $M list knowledge --limit 50

# ARCHIVE — wrapup'u soft arşivle (silinmez, gizlenir)
python3 $M archive wrapup wrapup-abc123-...

# DELETE — sadece knowledge için (wrapup ve strategy'de blok)
python3 $M delete knowledge knowledge-abc123-...

# STATS — index durumu
python3 $M stats
```

---

## 5. OTOMATIK ENTEGRASYONLAR

### 5.1 /wrapup ile entegrasyon (OTOMATIK)

`/wrapup` skill'i tamamlandığında:
1. NotebookLM'e ham özet (uzun) gönderilir — bu ZATEN var, dokunma
2. **YENİ:** 200-500 kelimelik damıtılmış özet `wrapup` namespace'e push edilir
3. Domain otomatik tespit: konuşulan ana konuya göre (akademik/eğitim/yazılım/kişisel/genel)

Damıtma şablonu (LLM'e ver):
```
Bu oturumda [3-5 cümle olay özeti].
Kararlar: [bullet, max 5].
Aksiyonlar: [bullet, max 5].
Değişen bilgi: [bullet, max 3 — knowledge namespace'e push adayları].
```

### 5.2 Skill çıktıları → knowledge (YARI-OTOMATIK)

Şu skill'ler tamamlandığında knowledge namespace'e push adayı çıkarılır:
- `deneme-analiz` → öğrenci profili güncellemesi
- `soru-turu-analiz` → öğrencinin zayıf kazanım pattern'i
- `akademik-revizyon` → hakem raporu dersi
- `gizli-sos` → öğrenci kişisel yol haritası özeti

**Kural:** Push etmeden önce kullanıcıya "bunu kalıcı not olarak hafızaya alayım mı?" diye sor. Onayla push.

### 5.3 Strateji kararları (MANUEL ONAYLI)

Kullanıcı şu cümlelerden birini kullandığında strategy push hazırla:
- "bundan sonra şöyle yapalım"
- "bu yaklaşımı kalıcılaştır"
- "bu kuralı hatırla"
- "şu kararı not al"

Push ederken sor:
- Bu yeni bir strateji mi yoksa mevcut bir tanesini supersede mi ediyor?
- Domain hangisi?
- Tags ne olmalı?

---

## 6. SORGU ÖNCESİ HAFIZA OKUMASI

Yeni bir göreve başlamadan önce ilgili namespace'lerden context çek (3-5 hit):

```bash
# Akademik göreve başlarken
python3 $M query all "[konu]" --domain akademik --top-k 5

# Öğrenci ile çalışmaya başlarken
python3 $M query knowledge "[öğrenci adı]" --domain egitim --top-k 5
python3 $M query strategy "rehberlik yaklaşımı" --domain egitim --top-k 3

# Yazılım projesinde
python3 $M query all "[proje/konu]" --domain yazilim --top-k 5
```

Çıkan hit'ler context'e dahil edilir, yanıtın bilgisi olur. Eski karar varsa süpersede'i takip et — `active` olanı kullan.

---

## 7. ÇAKIŞMA YÖNETİMİ — Tarım vs Genel

| Sorgu örneği | Hangi skill | Hangi index |
|--------------|-------------|-------------|
| "fındık zararlısı" | memory-pinecone | ibrahim-memory |
| "BKU ruhsatlı ilaç" | memory-pinecone | ibrahim-memory |
| "Eda öğrenci profili" | memory-3katman | ibrahim-3katman |
| "akademik strateji" | memory-3katman | ibrahim-3katman |
| "geçen hafta neyi konuştuk" | memory-3katman | ibrahim-3katman |
| "domates ekim takvimi" | memory-pinecone | ibrahim-memory |

İki skill mutual exclusive. Belirsizse kullanıcıya sor.

---

## 8. GÜVENLİK

- API key dosyada `chmod 600` korunur (`~/.claude/memory/pinecone_config_3katman.json`)
- `private=true` flag'li recordlar default sorguda gizlenir (öğrenci kişisel verisi için)
- Öğrenci tam adı + LGS verisi gibi hassas bilgilerde MUTLAKA `--private`
- Pinecone'a TC kimlik no, telefon, e-posta gibi kişisel veriler ASLA gönderilmez

---

## 9. BAKIM

- 6 aylık wrapup'ları `archive` ile soft-arşivle (yıllık temizlik)
- Outdated knowledge'ı upsert (aynı text → üzerine yaz) ile yenile
- Strategy'leri supersede et — silmek yerine
- `stats` ile vector sayısını izle (1M altında ücretsiz tier yeter)

---

## DOĞRULAMA

```bash
# Index sağlık
python3 ~/.claude/skills/memory-3katman/scripts/memory.py stats

# Beklenti: 3 namespace (wrapup, knowledge, strategy), dimension=1024, vectorType=dense
# Eğer namespace yoksa: ilk push henüz yapılmamış (boş index normal)
```
