# MIRABB Project

## Project Overview

**MIRABB** is a research project for **Handwritten Cyrillic OCR** (Optical Character Recognition) focused on Russian handwritten text. The project evaluates multiple TrOCR-based models on a combined dataset of handwritten Russian text images and measures their accuracy using standard OCR metrics (CER, WER).

### Key Features
- Multi-model OCR evaluation pipeline with TrOCR-based models
- Dataset combining **HWR200** and **School Notebooks RU** datasets
- Data augmentation (Gaussian noise, brightness, motion blur, elastic/grid distortion)
- Metrics calculation: CER (Character Error Rate), WER (Word Error Rate), character accuracy
- Performance measurement: latency, throughput, GPU memory usage
- Line detection using EasyOCR, recognition using TrOCR models

### Best Model
**TrOCR Raxtemur** (`raxtemur/trocr-base-ru`) achieved the best result with **CER ~54.7%** across 200+ images and 800+ experiments.

## Project Structure

```
mirabb/
├── src/                          # Source code
│   ├── models/                   # OCR model wrappers
│   │   ├── ocr_models/           # Model implementations
│   │   │   ├── trocr.py          # TrOCR models (Kazars, Raxtemur, Cyrillic)
│   │   │   ├── peter-crnn.py     # Peter CRNN (disabled, low quality)
│   │   │   └── reading_pipeline_peter.py  # Reading pipeline (disabled)
│   │   ├── __init__.py           # Model registry & factory
│   │   └── inference.py          # Model loading utilities
│   ├── data_preparation.py       # Dataset loading & preparation
│   ├── metrics.py                # CER, WER, performance metrics
│   ├── evaluate.py               # Validation pipeline
│   ├── eval_folder.py            # CLI: evaluate model on folder of images
│   └── infer_page.py             # CLI: run OCR inference on single image/folder
├── datasets/                     # Actual dataset data
│   ├── HWR200/                   # HWR200 handwritten dataset
│   └── school_notebooks_RU/      # School notebooks dataset
├── data/
│   ├── raw/                      # Raw dataset copies (symlinks or originals)
│   ├── processed/                # Augmented images
│   └── mini-test/                # Small test subset
├── new_file.ipynb                # Demo notebook (TrOCR Raxtemur)
├── testocrmetrics_modif.ipynb    # Evaluation notebook with full pipeline
├── results.txt                   # OCR output results
└── add to path.py                # Path utility for imports
```

## Available OCR Models

| Short Name | HuggingFace Model | Description |
|---|---|---|
| `trocr_kazars` | `kazars24/trocr-base-handwritten-ru` | Modern Russian handwriting |
| `trocr_raxtemur` | `raxtemur/trocr-base-ru` | TrOCR for Russian, trained on StackMix synthetic data (**best model**) |
| `trocr_cyrillic` | `cyrillic-trocr/trocr-handwritten-cyrillic` | Historical/Church Slavonic Cyrillic |

> Note: `peter_crnn` and `reading_pipeline_peter` models exist but are disabled due to very low quality on the target dataset.

## Dataset

The project combines two datasets:

1. **HWR200** (~44GB original) — 117 original + 585 augmented images
2. **School Notebooks RU** (~2GB original) — 300 original + 600 augmented images

**Augmentation types:**
- `gauss` — Gaussian noise
- `bright` — Brightness/contrast adjustment
- `motion` — Motion blur
- `elastic` — Elastic deformation
- `grid` — Grid distortion

## Key Commands

### Evaluate a model on a folder of images (with ground truth .txt files)
```bash
cd src
python eval_folder.py trocr_raxtemur /path/to/images --exts jpg,png,JPG
```

### Run inference on a single image or directory
```bash
cd src
python infer_page.py trocr_raxtemur /path/to/image.jpg
python infer_page.py trocr_raxtemur /path/to/folder --output /path/to/output_dir
```

### Run evaluation notebook
Open `testocrmetrics_modif.ipynb` in Jupyter/Colab for the full validation pipeline with metrics comparison.

### Run demo notebook
Open `new_file.ipynb` for an interactive demo of the TrOCR Raxtemur model with text detection visualization.

## Dependencies

- Python 3.10+
- PyTorch (CUDA recommended)
- `transformers` (TrOCRProcessor, VisionEncoderDecoderModel)
- `easyocr` (line detection)
- `python-Levenshtein` (CER/WER calculation)
- `pillow`, `opencv-python`, `numpy`, `pandas`
- `cer`, `werpy` (additional metrics)

Install CUDA-enabled PyTorch:
```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
```

## Architecture

### Model Pipeline
1. **Line Detection** — EasyOCR detects text regions/bounding boxes on the page
2. **Crop Extraction** — Each detected region is cropped with small padding
3. **Recognition** — Each crop is passed to TrOCR for text recognition
4. **Aggregation** — Recognized lines are joined into full-page text

### Evaluation Pipeline (`ValidationPipeline`)
1. Load dataset via `TestDataPreparer`
2. Run inference with each model
3. Calculate CER, WER, character accuracy, perfect rate
4. Optionally measure latency and GPU memory
5. Compare models in a summary table

### Metrics (`MetricsCalculator`)
- **CER** — Character Error Rate (Levenshtein distance at character level)
- **WER** — Word Error Rate (Levenshtein distance at word level)
- **BWER** — Bag-of-words WER
- **Character Accuracy** — `(len(ref) - edit_distance) / len(ref)`
- **Perfect Rate** — % of samples with CER == 0

## Conventions

- All CLI scripts in `src/` use `argparse` and can be run directly
- Model names follow the `trocr_<author>` convention
- Ground truth files use the same base name with `.txt` extension
- Russian language is used for print/output messages (e.g., "Загрузка модели...")
- Jupyter notebooks are the primary experimentation interface
- The `datasets/` directory at project root holds the actual data; `data/` may contain symlinks or processed copies

## Qwen Added Memories
- CONVERSATION HISTORY AND PROJECT CONTEXT — MIRABB Handwritten Cyrillic OCR Benchmark

## Project Goal
Сравнительный бенчмарк 3 open-source TrOCR-моделей для распознавания рукописной кириллицы на датасете HWR200. Написание сравнительно-обзорной статьи по результатам.

## Models Tested
1. kazars24/trocr-base-handwritten-ru (современный русский рукописный)
2. raxtemur/trocr-base-ru (синтетика StackMix, лучшая модель — CER ~54.7%)
3. cyrillic-trocr/trocr-handwritten-cyrillic (историческая кириллица)

## Baseline Project (forked from)
GitHub: https://github.com/Nadarsa/handwritten-ocr — MIPT × GreenData practicum. Использовал PaddleOCR для детекции строк, TrOCR для распознавания. Базовые метрики: CER, WER, Char Accuracy, Perfect Rate. 800+ экспериментов. В нашем проекте заменили PaddleOCR на EasyOCR.

## Files Modified
1. src/metrics.py — полностью переписан: добавлены cer(), wer(), batch_cer_wer(), _word_levenshtein() (исправлена бага — WER считался по символам в склеенной строке вместо уровня слов), NED, Char/Word F1, CER без пунктуации, CER без пробелов, length-binned CER/WER, confusion matrix export, Markdown-отчёты
2. src/eval_folder.py — подключён MetricsCalculator, флаги --report и --confusion-matrix, расширенный вывод метрик
3. src/evaluate.py — _print_summary() печатает NED, F1, CER без пунктуации, breakdown по длине текста и типам ошибок; compare_models() с новыми колонками + Markdown-таблица

## New Metrics Added
- NED (Normalized Edit Distance) — симметричный CER
- Char F1 / Word F1 — precision/recall/F1 без учёта порядка
- CER без пунктуации / CER без пробелов — robust-метрики
- Length-binned CER/WER (short 0-50, medium 51-200, long 201+)
- Confusion matrix export + error categorization (гласные, согласные, цифры, пунктуация)

## Experiment Plan (pending screenshots)
- Базовые метрики на 12 изображениях (HWR200, без аугментации), 3 модели, 3 GPU-конфигурации
- Новые метрики на 1, 12 и 100 изображениях
- Пользователь закинет скриншоты с результатами в папку проекта

## Planned Article Structure (based on EffOCR paper arXiv 2304.02737v2)
1. INTRODUCTION — проблема, вклад, краткий итог
2. METHODS — TrOCR архитектура, обзор 3 моделей, пайплайн (EasyOCR→crop→TrOCR→concat)
3. RELATED LITERATURE — Seq2Seq, CTC, contrastive OCR, HWR benchmarks
4. DATASET — HWR200, School Notebooks RU, аугментации, подвыборки 1/12/100
5. EVALUATION METRICS — базовые (CER, WER), расширенные (NED, F1, no punct, length-binned), performance (latency, GPU mem), error analysis (confusion matrix)
6. EXPERIMENTS — Setup, Baseline (12 img, 3 GPU), Новые метрики (1/12/100), Performance
7. RESULTS — Сравнение моделей, Влияние размера выборки, Анализ ошибок, Длина текста vs качество
8. DISCUSSION — Какая модель лучше, информативность метрик, рекомендации
9. REPRODUCIBILITY — open-source код, как запустить
10. LIMITATIONS — маленький датасет, zero-shot только, EasyOCR не идеален
11. CONCLUSION

Planned Figures: Fig1 (pipeline diagram), Fig2 (CER bar chart), Fig3 (CER vs N line plot), Fig4 (confusion heatmap), Fig5 (error categories), Fig6 (CER by text length). Planned Tables: Table1 (baseline metrics), Table2 (extended metrics), Table3 (performance), Table4 (top-10 errors), Table5 (full comparison).

## Key Technical Notes
- WER исправлен: раньше считал levenshtein_distance по склеенной строке символов, теперь — DP на уровне слов (_word_levenshtein)
- Детекция строк: EasyOCR (замена PaddleOCR)
- Проект на linux, директория /home/sereja/mirabb
- Python 3.13, PyTorch CUDA
