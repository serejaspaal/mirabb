from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, List

from PIL import Image
import numpy as np
import torch
from transformers import TrOCRProcessor, VisionEncoderDecoderModel
import easyocr

from . import BaseOCRModel, ImageLike


@dataclass
class _TrOCRConfig:
    model_name: str
    processor_name: Optional[str] = None


class _BaseTrOCRModel(BaseOCRModel):
    """Shared minimalistic wrapper around TrOCR models."""

    CONFIG: _TrOCRConfig

    def __init__(self) -> None:
        self.processor: Optional[TrOCRProcessor] = None
        self.model: Optional[VisionEncoderDecoderModel] = None
        self.device: str = "cuda" if torch.cuda.is_available() else "cpu"
        self.reader = None  # EasyOCR reader instance

    def load(self, device: str | None = None) -> None:
        if device is not None:
            self.device = device

        processor_name = self.CONFIG.processor_name or self.CONFIG.model_name
        self.processor = TrOCRProcessor.from_pretrained(processor_name)
        self.model = VisionEncoderDecoderModel.from_pretrained(self.CONFIG.model_name)
        self.model.to(self.device)
        self.model.eval()

        # Инициализация EasyOCR для детекции строк/областей текста
        # EasyOCR поддерживает русский язык ('ru')
        gpu = self.device == "cuda"
        print(f"Initializing EasyOCR with GPU={gpu}...")
        self.reader = easyocr.Reader(['ru'], gpu=gpu, verbose=False)
        print("EasyOCR initialized successfully")

    def _crop_lines(self, image: Image.Image) -> List[Image.Image]:
        """Разбивает страницу на кропы строк/областей с помощью EasyOCR.
        
        Использует readtext() для получения bounding boxes, но игнорирует распознанный текст.
        """
        if self.reader is None:
            raise RuntimeError("EasyOCR detector is not initialized. Call load() successfully before predict().")

        # Конвертируем PIL Image в numpy array (EasyOCR ожидает RGB numpy array)
        img_array = np.array(image)
        
        # Получаем bounding boxes с помощью EasyOCR
        # detail=1 возвращает полную информацию, включая bounding boxes
        # paragraph=False получаем отдельные строки/слова
        results = self.reader.readtext(img_array, detail=1, paragraph=False)
        
        if not results or len(results) == 0:
            # Если ничего не найдено, возвращаем всё изображение
            return [image]

        # Извлекаем bounding boxes и конвертируем их в numpy массивы
        polys = []
        for (bbox, text, confidence) in results:
            # bbox - это список из 4 точек: [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
            # Конвертируем в numpy array для удобной работы
            poly_array = np.array(bbox, dtype=np.float32)
            polys.append(poly_array)
        
        if not polys:
            return [image]

        # Сортируем полигоны сверху-вниз, слева-направо (приблизительный порядок чтения)
        sorted_polys = sorted(
            polys,
            key=lambda p: (np.mean([pt[1] for pt in p]), np.mean([pt[0] for pt in p])),
        )

        crops: List[Image.Image] = []
        for poly in sorted_polys:
            # poly уже в формате numpy array (4, 2)
            x_min = int(np.min(poly[:, 0]))
            y_min = int(np.min(poly[:, 1]))
            x_max = int(np.max(poly[:, 0]))
            y_max = int(np.max(poly[:, 1]))

            # Добавляем небольшой padding
            padding = 5
            x_min = max(0, x_min - padding)
            y_min = max(0, y_min - padding)
            x_max = min(image.width, x_max + padding)
            y_max = min(image.height, y_max + padding)

            # Убеждаемся, что координаты корректны
            if x_min >= x_max or y_min >= y_max:
                continue
                
            crop = image.crop((x_min, y_min, x_max, y_max))
            crops.append(crop)

        return crops if crops else [image]

    def predict(self, image: ImageLike) -> str:
        if self.processor is None or self.model is None:
            raise RuntimeError("Model is not loaded. Call load() first.")

        if isinstance(image, str):
            image = Image.open(image)
        image = image.convert("RGB")

        # Для целой страницы сначала детектируем строки/области, затем прогоняем каждый кроп через TrOCR
        crops = self._crop_lines(image)
        
        print(f"Detected {len(crops)} text regions")

        texts: List[str] = []
        for idx, crop in enumerate(crops):
            try:
                # Подготовка изображения для TrOCR
                pixel_values = self.processor(images=crop, return_tensors="pt").pixel_values.to(self.device)

                with torch.no_grad():
                    generated_ids = self.model.generate(pixel_values)

                text = self.processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
                text = text.strip()
                if text:
                    texts.append(text)
                    # print(f"  Region {idx+1}: {text[:50]}...")  # Опционально для отладки
            except Exception as e:
                print(f"Warning: Failed to process region {idx+1}: {e}")
                continue

        # Собираем полный текст страницы построчно
        return "\n".join(texts)


class TrOCRKazars(_BaseTrOCRModel):
    """kazars24/trocr-base-handwritten-ru — современная рукопись."""

    CONFIG = _TrOCRConfig(
        model_name="kazars24/trocr-base-handwritten-ru",
    )


class TrOCRRaxtemur(_BaseTrOCRModel):
    """raxtemur/trocr-base-ru — TrOCR для русского, обучен на синтетике StackMix."""

    CONFIG = _TrOCRConfig(
        model_name="raxtemur/trocr-base-ru",
    )


class TrOCRCyrillic(_BaseTrOCRModel):
    """cyrillic-trocr/trocr-handwritten-cyrillic — рукописная историческая/церковнославянская кириллица."""

    CONFIG = _TrOCRConfig(
        model_name="cyrillic-trocr/trocr-handwritten-cyrillic",
    )
 

class TrOCRKansallis(_BaseTrOCRModel):
    """Kansallisarkisto/cyrillic-htr-model — TrOCR-large для исторических рукописей."""

    CONFIG = _TrOCRConfig(
        model_name="Kansallisarkisto/cyrillic-htr-model",
        processor_name=None,  # загрузка по умолчанию не работает из-за структуры репозитория
    )