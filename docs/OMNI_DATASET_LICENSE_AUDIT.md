# Dataset-level licence and provenance review

**Reviewed:** 2026-12-20  
**Source:** `DrAbdulmalek/omni-medical-dictionaries` at `c648d7dd4fe8a89662fba3e8f1f29fd302967649`  
**Canonical destination:** `DrAbdulmalek/arabic-medical-glossary`

## Scope and evidence standard

Reviewed the source repository tree, root `LICENSE`, and all 25 dataset README files under `data/`. The source repository contains 30 data groups and 82 files. This is a repository-evidence audit, not a legal opinion: no direct permission from copyright holders was obtained and no jurisdiction-specific legal determination was made. Item-level Archive.org metadata for all 30 source identifiers was not independently retrieved in this pass; consequently, no uploader-supplied rights field or licence URL is being treated as verified evidence.

The root MIT file contains placeholder copyright fields (`[year] [fullname]`). The same placeholder appears in the source repository's MIT file. This is not a complete rights audit for bundled assets and does not automatically relicense books, scans, extracted dictionary entries, or third-party datasets. The exact upstream code-licence text was preserved at `licenses/omni-medical-dictionaries-MIT.txt`; the placeholders have not been guessed or silently replaced.

**Decision:** zero of the 30 groups is currently approved for redistribution into the canonical public repository. All remain held pending dataset-level rights and provenance evidence.

## Group-by-group disposition

| Dataset group | Files | Review status | Redistribution approved |
|---|---:|---|---:|
| `al-mawrid-al-qareeb` | 2 | HOLD_SOURCE_DOCUMENTATION_MISSING | لا |
| `al-mawrid-dictionary` | 2 | HOLD_LICENSE_REVIEW | لا |
| `al-mawrid-modern-dict` | 2 | HOLD_LICENSE_REVIEW | لا |
| `al-shamil-dictionary` | 4 | HOLD_LICENSE_REVIEW | لا |
| `arabic-dictionary-awde` | 2 | HOLD_SOURCE_DOCUMENTATION_MISSING | لا |
| `arabic-english-practical-2` | 2 | HOLD_LICENSE_REVIEW | لا |
| `arabic-english-practical-dictionary` | 1 | HOLD_SOURCE_DOCUMENTATION_MISSING | لا |
| `arabic-english-visual-dictionary` | 3 | HOLD_LICENSE_REVIEW | لا |
| `bilingual-dict-rsc` | 3 | HOLD_LICENSE_REVIEW | لا |
| `catafago-dict` | 3 | HOLD_PUBLIC_DOMAIN_REVIEW | لا |
| `elias-modern-dict` | 2 | HOLD_LICENSE_REVIEW | لا |
| `eng-ara-eng-dictionary` | 9 | BLOCKED_MIXED_RIGHTS | لا |
| `english-arabic-dictionary-1828` | 3 | HOLD_PUBLIC_DOMAIN_REVIEW | لا |
| `english-arabic-school-dictionary` | 3 | HOLD_LICENSE_REVIEW | لا |
| `hava-arabic-english-dictionary` | 2 | HOLD_LICENSE_REVIEW | لا |
| `hava-students-dict` | 2 | HOLD_LICENSE_REVIEW | لا |
| `hitti_medical_dictionary` | 2 | BLOCKED_ACCESS_RESTRICTION | لا |
| `madinah-arabic-book-3-key` | 3 | HOLD_LICENSE_REVIEW | لا |
| `oxford-doniach-dict` | 2 | HOLD_LICENSE_REVIEW | لا |
| `oxford-duden-pictorial-dictionary` | 2 | HOLD_LICENSE_REVIEW | لا |
| `oxford-essential-arabic` | 3 | HOLD_LICENSE_REVIEW | لا |
| `oxford-pictorial-arabic-dictionary` | 3 | HOLD_LICENSE_REVIEW | لا |
| `quran-arabic-english-clear` | 3 | HOLD_LICENSE_REVIEW | لا |
| `steingass-dict` | 3 | HOLD_PUBLIC_DOMAIN_REVIEW | لا |
| `syrian-pharma-reference` | 2 | HOLD_SOURCE_AND_PRIVACY_REVIEW | لا |
| `visual-dict-2009` | 3 | HOLD_LICENSE_REVIEW | لا |
| `visual-dict-2017` | 3 | HOLD_LICENSE_REVIEW | لا |
| `visual-dict-2020` | 3 | HOLD_LICENSE_REVIEW | لا |
| `visual-dict-dk` | 3 | HOLD_LICENSE_REVIEW | لا |
| `word-to-word-bilingual-dictionary` | 2 | HOLD_SOURCE_DOCUMENTATION_MISSING | لا |

## Specific evidence

### Explicitly blocked
- **`hitti_medical_dictionary`:** its README says the book is protected by Archive.org controlled lending and describes downloading through a BookReader proxy and AES-128-CTR decryption. Keep the PDF and extracted contents out of the canonical repository unless the rights holder grants permission.
- **`eng-ara-eng-dictionary`:** its README identifies Babylon dictionaries as copyrighted by Babylon Ltd, names a third-party Concise dictionary, and identifies ArabEyes/FreeDict under GPL. The combined CSV mixes components with different rights. Do not treat the combined file as MIT or import it as a single dataset.

### Historical candidates — not approved
- **`english-arabic-dictionary-1828`, `catafago-dict`, `steingass-dict`:** titles suggest historical works that may warrant a public-domain investigation. The repository READMEs link Archive.org scans but do not establish the relevant edition, publication facts, author death dates, jurisdiction, or status of modern scans/introductions. These are candidates for further verification, not approved assets.

### Missing source-level documentation
- **`al-mawrid-al-qareeb`, `arabic-dictionary-awde`, `arabic-english-practical-dictionary`, `syrian-pharma-reference`, `word-to-word-bilingual-dictionary`:** no dataset-specific README was present in the source folders reviewed. The Syrian pharmaceutical reference additionally needs verification of its official source, reuse terms, update rights, and the contents of its progress metadata before any public transfer.

### Archive.org-linked works without an explicit licence
The remaining Archive.org-linked dictionary and visual-dictionary folders provide source links and file sizes, but not a dataset-level redistribution grant. Availability for online lending or download does not itself establish a right to republish either the PDF or a transcription/OCR extraction. These remain held.

## Required evidence to release a group

For each group, add an evidence record containing:
1. Exact title, author/editor, edition, publication year, publisher, and source item identifier.
2. The rights holder and a primary-source licence or written redistribution permission.
3. The applicable jurisdiction and documented public-domain reasoning where claimed.
4. Whether OCR/transcription, modification, commercial use, and redistribution are permitted.
5. Attribution text and any share-alike, no-derivatives, or non-commercial restrictions.
6. Separate rights for scans, introductions, annotations, illustrations, and extracted databases where applicable.
7. A checksum and source commit/blob identity for the exact input reviewed.
8. Data-quality findings and a human-reviewed sample before any publication.

A source with unclear terms remains on hold. OCR does not remove copyright restrictions. A public-domain conclusion for an old text does not automatically clear a modern edition, scan, annotation, or database compilation.

## Import policy

- No dataset bytes have been copied to this repository.
- The manifest is metadata-only: paths, sizes, Git blob SHAs, source commit, and review status.
- The dry-run importer is read-only and reports structure/counts only; it is not an import or licence approval mechanism.
- Import must require a separate explicit allowlist entry after review, deterministic field mapping, provenance retention, duplicate/conflict reporting, and owner approval.
- Never silently replace an existing English-Arabic pair. Conflicts go to a review queue.


## External rights guidance consulted

- Internet Archive's own Rights help page says it does not guarantee the copyright status of items or the accuracy of rights information on item pages; users must ensure their use is non-infringing. Rights information may be supplied by the uploader: https://archivesupport.zendesk.com/hc/en-us/articles/360014759692-Rights
- Internet Archive's metadata documentation describes item-level `rights` and `licenseurl` fields. These fields are useful evidence to collect, but should be checked against the actual rights holder and licence terms: https://internetarchive.readthedocs.io/en/stable/metadata.html

These sources support the conservative hold policy; they do not establish the rights status of any specific dictionary in the source repository.
