from __future__ import annotations

import re
import string
import time
import json
from collections import defaultdict, Counter
from typing import List, Tuple, Dict, Optional, Callable
from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd
from Levenshtein import distance as levenshtein_distance


# ---------------------------------------------------------------------------
# Character / Unicode categories useful for Cyrillic OCR error breakdown
# ---------------------------------------------------------------------------

CYRILLIC_VOWELS = set("аеёиоуыэюяАЕЁИОУЫЭЮЯ")
CYRILLIC_CONSONANTS = set(
    "бвгджзйклмнпрстфхцчшщБВГДЖЗЙКЛМНПРСТФХЦЧШЩ"
)
CYRILLIC_SIGNS = set("ьъЬЪ")
CYRILLIC_ALL = CYRILLIC_VOWELS | CYRILLIC_CONSONANTS | CYRILLIC_SIGNS
DIGITS = set(string.digits)
PUNCTUATION = set(string.punctuation + "«»—…")
WHITESPACE = set(string.whitespace)


def _char_category(ch: str) -> str:
    """Return a human-readable category for a single character."""
    if ch in CYRILLIC_VOWELS:
        return "cyr_vowel"
    if ch in CYRILLIC_CONSONANTS:
        return "cyr_consonant"
    if ch in CYRILLIC_SIGNS:
        return "cyr_sign"
    if ch in DIGITS:
        return "digit"
    if ch in PUNCTUATION:
        return "punctuation"
    if ch in WHITESPACE:
        return "whitespace"
    return "other"


# ---------------------------------------------------------------------------
# Low-level standalone functions (imported by eval_folder.py etc.)
# ---------------------------------------------------------------------------

def cer(reference: str, hypothesis: str, *, normalize: bool = True) -> float:
    """Character Error Rate (fraction, 0..1+).  Returns 0.0 for empty reference."""
    if normalize:
        reference = _normalize_text(reference)
        hypothesis = _normalize_text(hypothesis)
    if len(reference) == 0:
        return 0.0
    return levenshtein_distance(reference, hypothesis) / len(reference)


def _word_levenshtein(ref_words: List[str], hyp_words: List[str]) -> int:
    """Edit distance on the word level (each word = one atomic unit)."""
    if not ref_words and not hyp_words:
        return 0
    n, m = len(ref_words), len(hyp_words)
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        curr = [i] + [0] * m
        for j in range(1, m + 1):
            cost = 0 if ref_words[i - 1] == hyp_words[j - 1] else 1
            curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[m]


def wer(reference: str, hypothesis: str, *, normalize: bool = True) -> float:
    """Word Error Rate (fraction, 0..1+).  Returns 0.0 for empty reference."""
    if normalize:
        reference = _normalize_text(reference)
        hypothesis = _normalize_text(hypothesis)
    ref_words = reference.split()
    hyp_words = hypothesis.split()
    if len(ref_words) == 0:
        return 0.0
    return _word_levenshtein(ref_words, hyp_words) / len(ref_words)


def batch_cer_wer(
    pairs: List[Tuple[str, str]], *, normalize: bool = True
) -> Tuple[float, float]:
    """Mean CER and WER over a list of (reference, hypothesis) pairs."""
    if not pairs:
        return 0.0, 0.0
    cers = [cer(r, h, normalize=normalize) for r, h in pairs]
    wers = [wer(r, h, normalize=normalize) for r, h in pairs]
    return float(np.mean(cers)), float(np.mean(wers))


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

def _normalize_text(text: str) -> str:
    text = text.lower()
    text = " ".join(text.split())
    return text


def _strip_punctuation(text: str) -> str:
    return re.sub(r"[^\w\s]", "", text)


def _strip_whitespace(text: str) -> str:
    return text.replace(" ", "").replace("\t", "").replace("\n", "")


# ---------------------------------------------------------------------------
# MetricsCalculator – full per-sample + batch summary
# ---------------------------------------------------------------------------

class MetricsCalculator:
    """Расчёт метрик валидации OCR"""

    def __init__(
        self,
        normalize: bool = True,
        compute_punctuation_robust: bool = True,
        compute_length_binned: bool = True,
        length_bins: Optional[Dict[str, Tuple[int, int]]] = None,
    ):
        self.normalize = normalize
        self.compute_punctuation_robust = compute_punctuation_robust
        self.compute_length_binned = compute_length_binned

        # Default bins: short (0-50), medium (51-200), long (201+)
        self.length_bins = length_bins or {
            "short": (0, 50),
            "medium": (51, 200),
            "long": (201, float("inf")),
        }

    # ---- single-sample metrics --------------------------------------------

    def calculate_cer(self, reference: str, hypothesis: str) -> Dict[str, float]:
        ref = _normalize_text(reference) if self.normalize else reference
        hyp = _normalize_text(hypothesis) if self.normalize else hypothesis

        edit_distance = levenshtein_distance(ref, hyp)
        cer_val = (edit_distance / len(ref) * 100) if len(ref) > 0 else 0
        normalized_cer = min(cer_val, 100.0)
        accuracy = ((len(ref) - edit_distance) / len(ref) * 100) if len(ref) > 0 else 0

        return {
            "cer": cer_val,
            "normalized_cer": normalized_cer,
            "accuracy": accuracy,
            "edit_distance": edit_distance,
            "reference_length": len(ref),
            "hypothesis_length": len(hyp),
        }

    @staticmethod
    def _word_levenshtein(ref_words: List[str], hyp_words: List[str]) -> int:
        """Edit distance on the word level (each word = one atomic unit)."""
        if not ref_words and not hyp_words:
            return 0
        n, m = len(ref_words), len(hyp_words)
        # Classic DP — ref_words as rows, hyp_words as columns
        prev = list(range(m + 1))
        for i in range(1, n + 1):
            curr = [i] + [0] * m
            for j in range(1, m + 1):
                cost = 0 if ref_words[i - 1] == hyp_words[j - 1] else 1
                curr[j] = min(
                    curr[j - 1] + 1,        # insertion
                    prev[j] + 1,              # deletion
                    prev[j - 1] + cost,       # substitution
                )
            prev = curr
        return prev[m]

    def calculate_wer(self, reference: str, hypothesis: str) -> Dict[str, float]:
        ref = _normalize_text(reference) if self.normalize else reference
        hyp = _normalize_text(hypothesis) if self.normalize else hypothesis

        ref_words = ref.split()
        hyp_words = hyp.split()

        edit_distance = self._word_levenshtein(ref_words, hyp_words)
        wer_val = (edit_distance / len(ref_words) * 100) if len(ref_words) > 0 else 0

        # Bag-of-words WER: words present in ref but missing in hyp
        ref_counts = Counter(ref_words)
        hyp_counts = Counter(hyp_words)
        missing = sum((ref_counts - hyp_counts).values())
        bwer = (missing / len(ref_words) * 100) if len(ref_words) > 0 else 0

        word_accuracy = ((len(ref_words) - edit_distance) / len(ref_words) * 100) if len(ref_words) > 0 else 0

        return {
            "wer": wer_val,
            "bwer": bwer,
            "delta_wer": wer_val - bwer,
            "word_accuracy": word_accuracy,
            "reference_words": len(ref_words),
            "hypothesis_words": len(hyp_words),
        }

    def calculate_ned(self, reference: str, hypothesis: str) -> float:
        """Normalized Edit Distance — symmetric variant in [0, 1]."""
        ref = _normalize_text(reference) if self.normalize else reference
        hyp = _normalize_text(hypothesis) if self.normalize else hypothesis
        denom = max(len(ref), len(hyp))
        if denom == 0:
            return 0.0
        return levenshtein_distance(ref, hyp) / denom

    def calculate_f1_char(self, reference: str, hypothesis: str) -> Dict[str, float]:
        """Character-level precision / recall / F1 using bag-of-chars."""
        ref = _normalize_text(reference) if self.normalize else reference
        hyp = _normalize_text(hypothesis) if self.normalize else hypothesis

        ref_counts = Counter(ref)
        hyp_counts = Counter(hyp)

        true_pos = sum((ref_counts & hyp_counts).values())
        false_pos = sum((hyp_counts - ref_counts).values())
        false_neg = sum((ref_counts - hyp_counts).values())

        precision = true_pos / (true_pos + false_pos) if (true_pos + false_pos) > 0 else 0.0
        recall = true_pos / (true_pos + false_neg) if (true_pos + false_neg) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

        return {
            "char_precision": precision * 100,
            "char_recall": recall * 100,
            "char_f1": f1 * 100,
        }

    def calculate_f1_word(self, reference: str, hypothesis: str) -> Dict[str, float]:
        """Word-level precision / recall / F1 (bag-of-words)."""
        ref = _normalize_text(reference) if self.normalize else reference
        hyp = _normalize_text(hypothesis) if self.normalize else hypothesis

        ref_words = ref.split()
        hyp_words = hyp.split()

        ref_counts = Counter(ref_words)
        hyp_counts = Counter(hyp_words)

        true_pos = sum((ref_counts & hyp_counts).values())
        false_pos = sum((hyp_counts - ref_counts).values())
        false_neg = sum((ref_counts - hyp_counts).values())

        precision = true_pos / (true_pos + false_pos) if (true_pos + false_pos) > 0 else 0.0
        recall = true_pos / (true_pos + false_neg) if (true_pos + false_neg) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

        return {
            "word_precision": precision * 100,
            "word_recall": recall * 100,
            "word_f1": f1 * 100,
        }

    def calculate_punctuation_robust_metrics(
        self, reference: str, hypothesis: str
    ) -> Dict[str, float]:
        """CER / WER computed after stripping punctuation — measures content quality ignoring punctuation errors."""
        ref_np = _strip_punctuation(_normalize_text(reference) if self.normalize else reference)
        hyp_np = _strip_punctuation(_normalize_text(hypothesis) if self.normalize else hypothesis)

        cer_np = (levenshtein_distance(ref_np, hyp_np) / len(ref_np) * 100) if len(ref_np) > 0 else 0
        ref_words_np = ref_np.split()
        hyp_words_np = hyp_np.split()
        wer_np = (
            self._word_levenshtein(ref_words_np, hyp_words_np) / len(ref_words_np) * 100
        ) if len(ref_words_np) > 0 else 0

        return {
            "cer_no_punct": cer_np,
            "wer_no_punct": wer_np,
        }

    def calculate_whitespace_stripped_cer(
        self, reference: str, hypothesis: str
    ) -> float:
        """CER computed after removing all whitespace — checks raw character correctness."""
        ref_nws = _strip_whitespace(_normalize_text(reference) if self.normalize else reference)
        hyp_nws = _strip_whitespace(_normalize_text(hypothesis) if self.normalize else hypothesis)
        if len(ref_nws) == 0:
            return 0.0
        return levenshtein_distance(ref_nws, hyp_nws) / len(ref_nws) * 100

    # ---- character error analysis -----------------------------------------

    def analyze_character_errors(self, reference: str, hypothesis: str) -> Dict:
        ref = _normalize_text(reference) if self.normalize else reference
        hyp = _normalize_text(hypothesis) if self.normalize else hypothesis

        # Use full Levenshtein alignment via the `Levenshtein` package editops
        from Levenshtein import editops

        ops = editops(ref, hyp)  # list of (tag, src_pos, tgt_pos)

        confusion_matrix: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        error_categories: Counter = Counter()

        substitutions = 0
        deletions = 0
        insertions = 0

        for tag, src_pos, tgt_pos in ops:
            if tag == "replace":
                true_ch = ref[src_pos] if src_pos < len(ref) else "<empty>"
                pred_ch = hyp[tgt_pos] if tgt_pos < len(hyp) else "<empty>"
                confusion_matrix[true_ch][pred_ch] += 1
                substitutions += 1
                error_categories[f"sub_{_char_category(true_ch)}"] += 1
            elif tag == "delete":
                deletions += 1
                true_ch = ref[src_pos] if src_pos < len(ref) else "<empty>"
                error_categories[f"del_{_char_category(true_ch)}"] += 1
            elif tag == "insert":
                insertions += 1
                pred_ch = hyp[tgt_pos] if tgt_pos < len(hyp) else "<empty>"
                error_categories[f"ins_{_char_category(pred_ch)}"] += 1

        # Flatten top confusion errors
        errors: List[Tuple[str, str, int]] = []
        for true_char, pred_dict in confusion_matrix.items():
            for pred_char, count in pred_dict.items():
                errors.append((true_char, pred_char, count))
        errors.sort(key=lambda x: x[2], reverse=True)

        return {
            "confusion_matrix": dict(confusion_matrix),
            "substitutions": substitutions,
            "deletions": deletions,
            "insertions": insertions,
            "error_categories": dict(error_categories),
            "top_errors": errors[:15],
        }

    # ---- length-binned metrics helper -------------------------------------

    def _assign_length_bin(self, ref_length: int) -> Optional[str]:
        for label, (lo, hi) in self.length_bins.items():
            if lo <= ref_length <= hi:
                return label
        return None

    # ---- batch evaluation -------------------------------------------------

    def evaluate_batch(self, references: List[str], hypotheses: List[str]) -> pd.DataFrame:
        if len(references) != len(hypotheses):
            raise ValueError("Length mismatch between references and hypotheses")

        rows: List[Dict] = []
        for i, (ref, hyp) in enumerate(zip(references, hypotheses)):
            cer_metrics = self.calculate_cer(ref, hyp)
            wer_metrics = self.calculate_wer(ref, hyp)
            error_analysis = self.analyze_character_errors(ref, hyp)
            f1_char = self.calculate_f1_char(ref, hyp)
            f1_word = self.calculate_f1_word(ref, hyp)
            ned = self.calculate_ned(ref, hyp)

            result: Dict[str, object] = {
                "sample_id": f"sample_{i}",
                "reference": ref,
                "hypothesis": hyp,
                "cer": cer_metrics["cer"],
                "normalized_cer": cer_metrics["normalized_cer"],
                "char_accuracy": cer_metrics["accuracy"],
                "wer": wer_metrics["wer"],
                "bwer": wer_metrics["bwer"],
                "delta_wer": wer_metrics["delta_wer"],
                "word_accuracy": wer_metrics["word_accuracy"],
                "edit_distance": cer_metrics["edit_distance"],
                "ned": ned * 100,
                "char_precision": f1_char["char_precision"],
                "char_recall": f1_char["char_recall"],
                "char_f1": f1_char["char_f1"],
                "word_precision": f1_word["word_precision"],
                "word_recall": f1_word["word_recall"],
                "word_f1": f1_word["word_f1"],
                "substitutions": error_analysis["substitutions"],
                "deletions": error_analysis["deletions"],
                "insertions": error_analysis["insertions"],
                "ref_length": cer_metrics["reference_length"],
                "hyp_length": cer_metrics["hypothesis_length"],
            }

            # Punctuation-robust metrics
            if self.compute_punctuation_robust:
                punct_metrics = self.calculate_punctuation_robust_metrics(ref, hyp)
                result["cer_no_punct"] = punct_metrics["cer_no_punct"]
                result["wer_no_punct"] = punct_metrics["wer_no_punct"]
                result["cer_ws_stripped"] = self.calculate_whitespace_stripped_cer(ref, hyp)

            # Length bin
            if self.compute_length_binned:
                result["length_bin"] = self._assign_length_bin(result["ref_length"]) or "other"

            rows.append(result)

        return pd.DataFrame(rows)

    # ---- summary statistics -----------------------------------------------

    def get_summary(self, df: pd.DataFrame) -> Dict:
        summary: Dict[str, object] = {
            "mean_cer": df["cer"].mean(),
            "std_cer": df["cer"].std(),
            "median_cer": df["cer"].median(),
            "min_cer": df["cer"].min(),
            "max_cer": df["cer"].max(),
            "mean_normalized_cer": df["normalized_cer"].mean(),
            "mean_wer": df["wer"].mean(),
            "std_wer": df["wer"].std(),
            "median_wer": df["wer"].median(),
            "mean_bwer": df["bwer"].mean(),
            "mean_delta_wer": df["delta_wer"].mean(),
            "mean_char_accuracy": df["char_accuracy"].mean(),
            "mean_word_accuracy": df["word_accuracy"].mean(),
            "mean_ned": df["ned"].mean(),
            "mean_char_precision": df["char_precision"].mean(),
            "mean_char_recall": df["char_recall"].mean(),
            "mean_char_f1": df["char_f1"].mean(),
            "mean_word_precision": df["word_precision"].mean(),
            "mean_word_recall": df["word_recall"].mean(),
            "mean_word_f1": df["word_f1"].mean(),
            "total_samples": len(df),
            "perfect_samples": int((df["cer"] == 0).sum()),
            "perfect_rate": (df["cer"] == 0).sum() / len(df) * 100,
            "mean_ref_length": df["ref_length"].mean(),
            "mean_hyp_length": df["hyp_length"].mean(),
            # Aggregate error counts
            "total_substitutions": int(df["substitutions"].sum()),
            "total_deletions": int(df["deletions"].sum()),
            "total_insertions": int(df["insertions"].sum()),
        }

        # Punctuation-robust summaries
        if "cer_no_punct" in df.columns:
            summary["mean_cer_no_punct"] = df["cer_no_punct"].mean()
            summary["mean_wer_no_punct"] = df["wer_no_punct"].mean()
            summary["mean_cer_ws_stripped"] = df["cer_ws_stripped"].mean()

        # Length-binned CER breakdown
        if "length_bin" in df.columns:
            for bin_name in self.length_bins:
                mask = df["length_bin"] == bin_name
                if mask.any():
                    summary[f"cer_{bin_name}"] = df.loc[mask, "cer"].mean()
                    summary[f"wer_{bin_name}"] = df.loc[mask, "wer"].mean()
                    summary[f"n_{bin_name}"] = int(mask.sum())

        return summary

    # ---- confusion matrix export ------------------------------------------

    def aggregate_confusion_matrix(self, references: List[str], hypotheses: List[str]) -> Dict[str, Dict[str, int]]:
        """Merge per-sample confusion matrices into one global matrix."""
        global_cm: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for ref, hyp in zip(references, hypotheses):
            analysis = self.analyze_character_errors(ref, hyp)
            for true_ch, preds in analysis["confusion_matrix"].items():
                for pred_ch, count in preds.items():
                    global_cm[true_ch][pred_ch] += count
        # Convert to regular dict for JSON serialisation
        return {k: dict(v) for k, v in global_cm.items()}

    def export_confusion_matrix_json(
        self,
        references: List[str],
        hypotheses: List[str],
        path: str,
    ) -> None:
        cm = self.aggregate_confusion_matrix(references, hypotheses)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cm, f, ensure_ascii=False, indent=2)

    def confusion_matrix_heatmap_data(
        self, references: List[str], hypotheses: List[str]
    ) -> Tuple[List[str], List[str], np.ndarray]:
        """Return (row_labels, col_labels, matrix) suitable for seaborn.heatmap."""
        cm = self.aggregate_confusion_matrix(references, hypotheses)
        all_true_chars = sorted(cm.keys())
        all_pred_chars = sorted(
            {pred for preds in cm.values() for pred in preds} | set(all_true_chars)
        )

        matrix = np.zeros((len(all_true_chars), len(all_pred_chars)), dtype=int)
        for i, tc in enumerate(all_true_chars):
            for j, pc in enumerate(all_pred_chars):
                matrix[i, j] = cm.get(tc, {}).get(pc, 0)

        return all_true_chars, all_pred_chars, matrix


# ---------------------------------------------------------------------------
# PerformanceMetrics — unchanged interface, small improvements
# ---------------------------------------------------------------------------

class PerformanceMetrics:
    """Метрики производительности"""

    def measure_latency(
        self,
        inference_fn: Callable,
        test_images: List,
        warmup: int = 3,
        iterations: int = 10,
    ) -> Dict:
        """
        Измерение латентности.

        warmup: прогрев GPU/кэша (первые запуски медленнее)
        iterations: повторные измерения для статистики
        """
        # Warmup
        for i in range(warmup):
            _ = inference_fn(test_images[i % len(test_images)])

        # Измерение
        latencies = []
        for i in range(iterations):
            img = test_images[i % len(test_images)]
            start = time.perf_counter()
            _ = inference_fn(img)
            end = time.perf_counter()
            latencies.append((end - start) * 1000)

        latencies = np.array(latencies)
        mean_latency_ms = float(np.mean(latencies))

        return {
            "mean_latency_ms": mean_latency_ms,
            "mean_latency_sec": mean_latency_ms / 1000,
            "std_latency_ms": float(np.std(latencies)),
            "p50_latency_ms": float(np.percentile(latencies, 50)),
            "p95_latency_ms": float(np.percentile(latencies, 95)),
            "p99_latency_ms": float(np.percentile(latencies, 99)),
            "min_latency_ms": float(np.min(latencies)),
            "max_latency_ms": float(np.max(latencies)),
            "throughput_per_sec": 1000 / mean_latency_ms if mean_latency_ms > 0 else 0,
            "iterations": iterations,
        }

    def measure_gpu_memory(self) -> Dict:
        try:
            import torch

            if torch.cuda.is_available():
                return {
                    "allocated_mb": torch.cuda.memory_allocated() / 1024 / 1024,
                    "max_allocated_mb": torch.cuda.max_memory_allocated() / 1024 / 1024,
                    "reserved_mb": torch.cuda.memory_reserved() / 1024 / 1024,
                    "max_reserved_mb": torch.cuda.max_memory_reserved() / 1024 / 1024,
                    "device": torch.cuda.get_device_name(0),
                }
            return {"error": "CUDA not available"}
        except ImportError:
            return {"error": "PyTorch not installed"}


# ---------------------------------------------------------------------------
# Report generation helpers
# ---------------------------------------------------------------------------

def models_comparison_markdown(reports: List[Dict]) -> str:
    """Generate a Markdown comparison table from a list of model reports."""
    lines: List[str] = []
    lines.append("# Сравнение моделей\n")

    # Quality table
    lines.append("## Метрики качества\n")
    lines.append("| Модель | CER% | WER% | NED% | Char F1% | Word F1% | CER без пунктуации% | Perfect Rate% |")
    lines.append("|--------|------|------|------|----------|----------|---------------------|---------------|")

    for report in reports:
        acc = report["accuracy_metrics"]
        row = (
            f"| {report['model_name']} "
            f"| {acc['mean_cer']:.2f} "
            f"| {acc['mean_wer']:.2f} "
            f"| {acc.get('mean_ned', 0):.2f} "
            f"| {acc.get('mean_char_f1', 0):.2f} "
            f"| {acc.get('mean_word_f1', 0):.2f} "
            f"| {acc.get('mean_cer_no_punct', 'N/A')} "
            f"| {acc['perfect_rate']:.1f} |"
        )
        lines.append(row)

    # Performance table
    lines.append("")
    lines.append("## Производительность\n")
    lines.append("| Модель | Latency ms | P95 ms | Throughput samples/sec | GPU Memory MB |")
    lines.append("|--------|-----------|--------|----------------------|---------------|")

    for report in reports:
        perf = report.get("performance_metrics", {})
        gpu = perf.get("gpu_memory", {})
        gpu_str = f"{gpu.get('max_allocated_mb', 0):.1f}" if "max_allocated_mb" in gpu else "N/A"
        row = (
            f"| {report['model_name']} "
            f"| {perf.get('mean_latency_ms', 0):.1f} "
            f"| {perf.get('p95_latency_ms', 0):.1f} "
            f"| {perf.get('throughput_per_sec', 0):.2f} "
            f"| {gpu_str} |"
        )
        lines.append(row)

    # Length-binned breakdown
    has_bins = any(
        f"cer_{b}" in report["accuracy_metrics"]
        for report in reports
        for b in ("short", "medium", "long")
    )
    if has_bins:
        lines.append("")
        lines.append("## CER по длине текста\n")
        lines.append("| Модель | CER short | CER medium | CER long |")
        lines.append("|--------|----------|-----------|---------|")
        for report in reports:
            acc = report["accuracy_metrics"]
            row = (
                f"| {report['model_name']} "
                f"| {acc.get('cer_short', 'N/A')} "
                f"| {acc.get('cer_medium', 'N/A')} "
                f"| {acc.get('cer_long', 'N/A')} |"
            )
            lines.append(row)

    # Error type breakdown
    lines.append("")
    lines.append("## Типы ошибок (агрегированные)\n")
    lines.append("| Модель | Substitutions | Deletions | Insertions |")
    lines.append("|--------|--------------|-----------|------------|")
    for report in reports:
        acc = report["accuracy_metrics"]
        row = (
            f"| {report['model_name']} "
            f"| {acc.get('total_substitutions', 0)} "
            f"| {acc.get('total_deletions', 0)} "
            f"| {acc.get('total_insertions', 0)} |"
        )
        lines.append(row)

    return "\n".join(lines)


def models_comparison_html_table(reports: List[Dict]) -> str:
    """Generate a simple HTML table comparing models."""
    md = models_comparison_markdown(reports)
    # Minimal conversion: wrap in <pre>
    return f"<pre>\n{md}\n</pre>"
