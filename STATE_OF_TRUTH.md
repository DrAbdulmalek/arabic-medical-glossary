# State of Truth — المسارد الطبية العربية

> **الإصدار:** 2.2  
> **آخر تحديث:** 2026-12-20  
> **الغرض:** نقطة مرجعية لحالة المستودع وسياسة توحيده، مع الاحتفاظ بالأقسام التاريخية أدناه إلى أن تُراجع بالكامل.

## الحالة المرجعية الحالية

- `arabic-medical-glossary` هو المستودع الأساسي المعتمد للمسارد والمعاجم الطبية.
- `omni-medical-dictionaries` مصدر وارد للتوحيد، ويبقى دون حذف أو تعديل.
- بدأ نقل أنماط استخراج المسارد القابلة لإعادة الاستخدام إلى `processors/glossary_parser.py`.
- أُضيفت اختبارات اصطناعية لأنماط الفواصل الثنائية اللغة وتنسيق Markdown bold.
- لم تُنسخ بيانات القواميس أو ملفات PDF من المستودع المصدر.
- سجل الجرد `data/import-manifests/omni-medical-dictionaries-2026-12-20.json` يحتوي 82 ملفاً ضمن 30 مجموعة؛ لا توجد مجموعة معتمدة حالياً لإعادة التوزيع.
- مراجعة التراخيص: `docs/OMNI_DATASET_LICENSE_AUDIT.md`؛ مراجعة التوحيد: `docs/OMNI_DICTIONARY_CONSOLIDATION.md`.
- أضيفت أداة فحص Dry-run للقراءة فقط `scripts/dry_run_dictionary_import.py`؛ لا تنقل البيانات ولا تكتب في قاعدة البيانات. فحص CSV/TSV للمجموعات المحجوزة يتطلب `--inspect-held` صراحة.
- لم تُجرَ مقارنة تعارضات مع القاموس الأساسي لعدم وجود تعيين أعمدة معتمد؛ ملف `config/dictionary-import-mappings.json` فارغ عمداً.
- أُضيفت معرفات 24 مجموعة من Archive.org إلى سجل الجرد؛ ست مجموعات لا تملك معرفاً واحداً موثقاً أو هي مصادر مختلطة.
- أُضيف `scripts/archive_metadata_audit.py` لجلب حقول metadata العامة المحددة فقط؛ لا ينزّل الملفات أو النصوص ولا يصدر حكماً قانونياً.
- مراجعة المعرفات وقواعد تقييم بيانات الحقوق في `docs/ARCHIVE_METADATA_REVIEW.md`. حقول الحقوق/الترخيص التي يرفعها المستخدمون تبقى أدلة أولية غير متحققة.
- أُضيف CI job بصلاحية `contents: read` لاختبارات الأمان الاصطناعية وفحص metadata الوصفية. لا توجد نتيجة CI ناجحة مثبتة حتى الآن لهذا الفرع.
- جميع مجموعات البيانات لا تزال محجوبة عن الاستيراد حتى إثبات الترخيص والمصدر والتوثيق.

> الأقسام التالية تصف خط أساس تاريخياً وقد لا تعكس جميع الملفات الحالية. لا تُستخدم لتبرير نقل بيانات أو تنفيذ عمليات جمع دون مراجعة الحالة الفعلية.


## هيكل المستودع

| المسار | الوصف | الملفات الرئيسية |
|--------|-------|-----------------|
| `glossaries/` | مسارد الجمل والعبارات المتقابلة (phrase-level) | `*.csv` (~80 ملف) |
| `terms/` | قواعد المصطلحات المفردية (term-level) | `*.csv` (~30 ملف) |
| `cleaned/` | البيانات المنظفة والموحدة | `cleaned_glossary.csv`, `comprehensive_glossary.csv` |
| `data/` | البيانات المجمعة للنشر | `all_pairs.csv`, `all_pairs.jsonl`, `terms.csv`, `sentences.csv` |
| `ocr_output/` | مخرجات OCR من النشرات الدوائية | `*.txt` (~90 ملف) |
| `src/` | نظام الإدارة المتقدم (Calibre-inspired) — 14 وحدة برمجية | `db_manager.py`, `data_cleaner.py`, `source_merger.py`, `exporter.py`, `quality_checker.py`, `statistics.py`, `backup_system.py`, `auto_ingestion.py`, `plugin_manager.py`, `provenance.py`, `format_converter.py`, `cli.py` |
| `tests/` | 47 اختبار | `test_db_manager.py`, `test_data_cleaner.py`, `test_source_merger.py`, `test_exporter.py`, `test_quality_checker.py`, `test_statistics.py`, `test_backup_system.py`, `test_auto_ingestion.py`, `test_plugin_manager.py`, `test_provenance.py`, `test_format_converter.py`, `test_cli.py` |
| `scripts/` | أدوات البناء والنشر | `build_database.py`, `bilingual_collector.py`, `build_local.py`, `upload_to_hf.py` |

---

## المحتوى الحالي

- **المصادر:** مسارد مستخلصة من نشرات Hama Pharma ومنتجاتها الدوائية (~80 منتج)
- **المستوى:** term-level + phrase-level
- **اللغات:** عربي ↔ إنجليزي
- **التصنيفات:** مصطلحات طبية، أسماء أدوية، تفاعلات، موانع استعمال، جرعات، آثار جانبية، محاذير، مؤشرات استعمال، التركيب، حركية الدواء

---

## آخر التغييرات الجوهرية

| # | الـ Commit | التاريخ | الوصف |
|---|-----------|---------|-------|
| 1 | `calibre-v2` | 2026-07-15 | إضافة نظام إدارة متقدم مستوحى من Calibre — 15 ميزة، 14 وحدة، 47 اختبار، مستودع API منفصل |

---

## ملاحظات للنماذج الذكية

1. هذا مستودع **مصطلحات طبية عربية-إنجليزية** مستخلصة من نشرات دوائية حقيقية
2. كل مصطلح/عبارة يجب أن يكون **ثنائي اللغة** — سطر عربي وآخر إنجليزي
3. لا تُضف مصطلحات من خارج المصادر الموجودة
4. المسارد في `glossaries/` هي عبارات وجمل متقابلة (phrase-level)
5. المصطلحات في `terms/` هي كلمات مفردة (term-level)
6. البيانات المُنظفة النهائية في `cleaned/` و `data/`
7. النظام المتقدم متاح في `src/` — اقرأ `CALIBRE_FEATURES.md` للتفاصيل الكاملة
8. REST API منفصل في `../glossary-api/`

---

## المستودعات المرتبطة

| المستودع | الرابط | الوصف |
|----------|--------|-------|
| `arabic-medical-glossary` | `./` (الحالي) | المسارد الطبية + نظام الإدارة المتقدم (Calibre-inspired) |
| `glossary-api` | `../glossary-api/` | REST API منفصل للاستعلام عن المصطلحات |