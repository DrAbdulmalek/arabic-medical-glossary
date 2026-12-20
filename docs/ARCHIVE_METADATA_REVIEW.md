# Archive.org item metadata review

**Source repository:** `DrAbdulmalek/omni-medical-dictionaries`  
**Canonical repository:** `DrAbdulmalek/arabic-medical-glossary`  
**Source commit:** `c648d7dd4fe8a89662fba3e8f1f29fd302967649`

## Scope

The 24 identifiers below were transcribed from the source repository's dataset README files. Six dataset groups have no single Archive.org identifier in those READMEs: `al-mawrid-al-qareeb`, `arabic-dictionary-awde`, `arabic-english-practical-dictionary`, `eng-ara-eng-dictionary`, `syrian-pharma-reference`, and `word-to-word-bilingual-dictionary`. The English-Arabic-English collection is mixed-origin and must be assessed component by component.

| Dataset group | Archive.org identifier |
|---|---|
| `al-mawrid-dictionary` | `hosamaldin` |
| `al-mawrid-modern-dict` | `Al-mawridAModernArabic-englishDictionary--` |
| `al-shamil-dictionary` | `RAM2006ENAR` |
| `arabic-english-practical-2` | `ArabicEnglishEnglishArabicPracticalDictionary` |
| `arabic-english-visual-dictionary` | `arabic-english-bilingual-visual-dictionary_202301` |
| `bilingual-dict-rsc` | `the-bilingual-dictionary-arabic-english` |
| `catafago-dict` | `bub_gb_HssafteBbqYC` |
| `elias-modern-dict` | `in.ernet.dli.2015.108727` |
| `english-arabic-dictionary-1828` | `anenglishandara03catagoog` |
| `english-arabic-school-dictionary` | `englisharabicdic00wort` |
| `hava-arabic-english-dictionary` | `HavaBookmarks` |
| `hava-students-dict` | `arabicenglishdic00hava` |
| `hitti_medical_dictionary` | `hittisnewmedical0000hitt` |
| `madinah-arabic-book-3-key` | `arabic-language-madinah-arabic-book-3-part-2-color-english-key` |
| `oxford-doniach-dict` | `the-oxford-english-arabic-dictionary-of-current-usage-by-nakdimon-s.-doniach` |
| `oxford-duden-pictorial-dictionary` | `oxford-duden_pictorial_english_dictionary_with_english-arabic_index_201705` |
| `oxford-essential-arabic` | `OXFRD2010AREN` |
| `oxford-pictorial-arabic-dictionary` | `20200411_20200411_2132` |
| `quran-arabic-english-clear` | `quran-arabic-english-clearquran_20210307` |
| `steingass-dict` | `cu31924026873194` |
| `visual-dict-2009` | `arabic-english-bilingual-visual-dictionary-2009` |
| `visual-dict-2017` | `arabic-english-bilingual-visual-dictionary_201704` |
| `visual-dict-2020` | `arabic-english-bilingual-visual-dictionary_202009` |
| `visual-dict-dk` | `arabic-english-bilingual-visual-dictionary-dk-visual-dictionaries-by-dk` |

## Automated metadata-only lookup

`scripts/archive_metadata_audit.py` requests only the public JSON metadata endpoint:

`https://archive.org/metadata/<identifier>`

It allowlists identifier, title, creator, date/year, publisher, rights, license URL, collection, and media type. It does not retrieve item file lists, book files, scans, OCR text, or dictionary records. It rejects unsafe identifiers and caps each metadata response at 2 MiB.

The dedicated CI job is configured to run this lookup and print the selected metadata for review. **No workflow run or status has yet been associated with the current PR head**, so the item-level metadata has not yet been confirmed by execution. The output, when run, is ephemeral in the CI runner and is not committed to the repository.

## Rights decision rules

- An Archive.org `rights` or `licenseurl` field is uploader-supplied metadata and is only a lead.
- A missing field is not evidence that an item is public domain.
- A rights string claiming public domain is not accepted without checking the work's author, edition, publication date, publisher, jurisdiction, and any separate rights in scans, introductions, illustrations, annotations, and databases.
- A Creative Commons or other licence URL must be checked for the exact work, version, rights holder, attribution, and permitted uses.
- A controlled-lending or borrow-only item remains blocked unless the rights holder grants redistribution permission.
- No metadata response automatically changes a dataset's `redistribution_approved` value.

**Current approval count: zero.** A human-reviewed evidence record is required before any dataset can be released or imported.
