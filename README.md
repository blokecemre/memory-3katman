# memory-3katman

> Üç katmanlı Pinecone semantik hafıza sistemi — Claude Code Skill.
> Wrapup (oturum özeti) · Knowledge (kalıcı bilgi) · Strategy (kararlar).

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Pinecone](https://img.shields.io/badge/pinecone-integrated--embeddings-6366f1)

## Ne işe yarar?

Claude Code (veya başka bir LLM agent) için **kalıcı, semantik aranabilir hafıza** sağlar.
Üç farklı amaca yönelik üç katman:

| Katman | Amaç | Yazım modu |
|--------|------|------------|
| **wrapup** | Oturum sonu özetleri (200-500 kelime damıtılmış) | append-only — silinmez, sadece arşivlenir |
| **knowledge** | Kalıcı bilgi: profiller, prosedürler, gerçekler | upsert — aynı içerik üzerine yazılır |
| **strategy** | Kararlar, "şöyle yaparız" kuralları, tercihler | supersede — eski karar `superseded_by` ile saklanır (audit trail) |

Pinecone'un **integrated embeddings** özelliğini kullanır — `multilingual-e5-large` modeli ile Türkçe semantik arama doğrudan sunucuda yapılır, lokal embedding gerekmez. CLI yalnızca Python `urllib` kullanır, bağımlılık yoktur.

## Hızlı başlangıç

### 1. Pinecone hesabı + API key
[app.pinecone.io](https://app.pinecone.io) → ücretsiz hesap → API key oluştur (`pcsk_...`).

### 2. Skill'i klonla

```bash
git clone https://github.com/blokecemre/memory-3katman.git ~/.claude/skills/memory-3katman
```

### 3. Index'i oluştur ve config'i yaz

```bash
cd ~/.claude/skills/memory-3katman
PINECONE_API_KEY=pcsk_xxx python3 scripts/setup_index.py --name my-3katman
```

Bu komut:
- Pinecone'da `my-3katman` adıyla integrated-embedding index oluşturur (1024 dim, multilingual-e5-large, aws/us-east-1)
- `~/.claude/memory/pinecone_config_3katman.json` config'ini yazar (chmod 600)

### 4. Doğrula

```bash
python3 scripts/memory.py stats
```

3 namespace (boş olabilir, ilk push henüz yapılmamış) ve `dimension=1024` görmeli.

### 5. İlk push

```bash
M=~/.claude/skills/memory-3katman/scripts/memory.py
python3 $M push knowledge "İlk kalıcı notum: bu sistem multilingual e5-large kullanır." --domain genel --tags "first"
python3 $M query all "kalıcı not"
```

## Komut referansı

```bash
M=~/.claude/skills/memory-3katman/scripts/memory.py

# Push (insert/upsert)
python3 $M push wrapup    "..." --domain genel --tags "session"
python3 $M push knowledge "..." --domain egitim --confidence high
python3 $M push strategy  "..." --domain akademik --allow-new-strategy

# Strategy supersede (eskisini superseded_by ile işaretler)
python3 $M push strategy "..." --supersedes OLD_ID --allow-new-strategy
python3 $M supersede OLD_ID "yeni strateji metni" --domain akademik

# Query
python3 $M query knowledge "..." --domain egitim --top-k 5
python3 $M query all "..."                            # tüm namespace'ler
python3 $M query strategy "..." --include-superseded  # audit trail

# Bakım
python3 $M list knowledge --limit 50
python3 $M archive wrapup WRAPUP_ID                   # soft archive
python3 $M delete knowledge KNOWLEDGE_ID              # hard delete (sadece knowledge)
python3 $M stats
```

`delete` komutu `wrapup` ve `strategy` namespace'lerinde **bilerek bloklu** — wrapup için `archive`, strategy için `supersede` kullan.

## Metadata şeması

Her record şu alanları taşır:

```json
{
  "namespace": "wrapup|knowledge|strategy",
  "domain": "akademik|egitim|yazilim|kisisel|genel",
  "date": "2026-05-01",
  "created_at": "2026-05-01T16:12:27",
  "tags": ["session", "v3.1"],
  "source": "...",
  "confidence": "high|medium|low",
  "private": false,
  "active": true,
  "supersedes": "strategy-...",
  "superseded_by": "strategy-...",
  "superseded_at": "..."
}
```

Filtreleme:
- `--domain X` → sadece o domain
- `--include-private` → varsayılanda gizli olan kişisel kayıtları dahil et
- `--include-superseded` → eski/değişmiş stratejileri de göster

## Mimari kararlar

- **3 katman** birden fazla namespace olarak değil, kullanım niyetine göre tasarlandı: wrapup append-only çünkü oturum tarihçesi audit içindir; knowledge upsert çünkü gerçekler güncellenir ama versiyonlanmaz; strategy supersede çünkü kararların evrimi önemlidir.
- **Integrated embeddings** seçildi çünkü lokal model yüklemek (sentence-transformers ~500MB) ve embedding hesaplaması gereksiz — Pinecone tarafında sunucuda yapılır.
- **`urllib` only** — `pinecone-client` paket bağımlılığı yok. Python 3.9+ stdlib yeterli, taşınabilirlik kolay.
- **Config dosyası ayrı** (`~/.claude/memory/pinecone_config_3katman.json`) — skill kodu repo'da, sırlar değil. `MEMORY_3KATMAN_CONFIG` env var ile override edilebilir.

## Claude Code skill olarak kullanım

`SKILL.md` Claude Code'un Skill formatına uygun yazıldı (frontmatter + Türkçe tetikleyici listesi). `~/.claude/skills/memory-3katman/` altına klonlandığında otomatik yüklenir. Tetikleyici örnekleri: `hatirla`, `kaydet`, `geçmişte ne dedik`, `memory query`, `bunu kalıcılaştır`.

`/wrapup` skill'inle entegre edersen oturum özetleri otomatik wrapup namespace'e gider. Detaylar `SKILL.md` § 5'te.

## Güvenlik

- API key dosyada `chmod 600` korunur
- `.gitignore` `*config*.json` dosyalarını dışlar — yanlışlıkla commit önlenir
- `private=true` flag'li recordlar default sorguda gizli (kişisel veri için)
- Pinecone'a TC kimlik no, telefon, e-posta gibi PII gönderme

## Katkı

Issue ve PR açabilirsin. Repo Karpathy davranış prensiplerine göre yazılmıştır
([forrestchang/andrej-karpathy-skills](https://github.com/forrestchang/andrej-karpathy-skills)):
think before coding, simplicity first, surgical changes, goal-driven execution.

## Lisans

MIT — `LICENSE` dosyasına bak.
