"""
历史处方数据加载器
从JSONL文件加载历史处方数据
"""
import json
import hashlib
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional


@dataclass
class Prescription:
    """处方数据结构"""
    prescription_id: str
    patient_id: str
    patient_name: str
    doctor_id: str
    doctor_name: str
    department: str
    diagnosis_text: str
    drugs: List[Dict[str, Any]]
    original_review_result: Dict[str, Any]
    original_review_timestamp: str
    raw_data: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Prescription":
        """从字典创建处方对象"""
        return cls(
            prescription_id=data.get("prescription_id", ""),
            patient_id=data.get("patient_id", ""),
            patient_name=data.get("patient_name", ""),
            doctor_id=data.get("doctor_id", ""),
            doctor_name=data.get("doctor_name", ""),
            department=data.get("department", ""),
            diagnosis_text=data.get("diagnosis_text", ""),
            drugs=data.get("drugs", []),
            original_review_result=data.get("original_review_result", {}),
            original_review_timestamp=data.get("original_review_timestamp", ""),
            raw_data=data.get("raw_data", data),
        )

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "prescription_id": self.prescription_id,
            "patient_id": self.patient_id,
            "patient_name": self.patient_name,
            "doctor_id": self.doctor_id,
            "doctor_name": self.doctor_name,
            "department": self.department,
            "diagnosis_text": self.diagnosis_text,
            "drugs": self.drugs,
            "original_review_result": self.original_review_result,
            "original_review_timestamp": self.original_review_timestamp,
            "raw_data": self.raw_data,
        }


class PrescriptionLoader:
    """历史处方数据加载器"""

    def __init__(self, file_path: str):
        """
        初始化加载器

        Args:
            file_path: JSONL文件路径
        """
        self.file_path = file_path
        self._cache: List[Prescription] = []
        self._cache_loaded = False

    def load_all(self) -> List[Prescription]:
        """
        加载所有处方数据

        Returns:
           处方列表
        """
        if self._cache_loaded:
            return self._cache

        prescriptions = []
        with open(self.file_path, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    prescription = Prescription.from_dict(data)
                    prescriptions.append(prescription)
                except json.JSONDecodeError as e:
                    raise ValueError(f"JSON解析失败 (第{line_num}行): {e}")
                except Exception as e:
                    raise ValueError(f"处方数据格式错误 (第{line_num}行): {e}")

        self._cache = prescriptions
        self._cache_loaded = True
        return prescriptions

    def load_batch(self, start: int = 0, count: Optional[int] = None) -> List[Prescription]:
        """
        批量加载处方数据

        Args:
            start: 起始索引
            count: 加载数量，None表示加载到末尾

        Returns:
           处方列表
        """
        all_prescriptions = self.load_all()
        if count is None:
            return all_prescriptions[start:]
        return all_prescriptions[start:start + count]

    def get_by_id(self, prescription_id: str) -> Optional[Prescription]:
        """
        根据处方ID获取处方

        Args:
            prescription_id: 处方ID

        Returns:
            处方对象，不存在返回None
        """
        prescriptions = self.load_all()
        for prescription in prescriptions:
            if prescription.prescription_id == prescription_id:
                return prescription
        return None

    def count(self) -> int:
        """
        获取处方总数

        Returns:
            处方数量
        """
        return len(self.load_all())

    def clear_cache(self):
        """清除缓存"""
        self._cache = []
        self._cache_loaded = False