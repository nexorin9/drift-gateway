"""
M1 数据接入层：解析医保局目录JSON、HIS药品字典快照、LIS检验项目关联表，生成标准化中间态
"""
from pathlib import Path
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, field
import json

from drift_gateway.models.schemas import (
    CatalogEntry,
    HisDrugEntry,
    LisMappingEntry,
    DriftRecord,
)


@dataclass
class IntakeResult:
    """摄入结果容器"""
    catalog_entries: List[CatalogEntry] = field(default_factory=list)
    his_entries: List[HisDrugEntry] = field(default_factory=list)
    lis_entries: List[LisMappingEntry] = field(default_factory=list)
    parse_errors: List[Dict[str, Any]] = field(default_factory=list)


class NationalCatalogParser:
    """医保目录解析器"""

    def parse_catalog_file(self, path: Path) -> List[CatalogEntry]:
        """解析医保局目录JSON文件"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return self.parse_catalog_json(data)
        except json.JSONDecodeError as e:
            raise IntakeParseError(f"Invalid JSON in catalog file: {e}")
        except Exception as e:
            raise IntakeParseError(f"Failed to read catalog file: {e}")

    def parse_catalog_json(self, raw: dict) -> List[CatalogEntry]:
        """解析医保目录JSON数据，处理字段映射"""
        entries = []
        # 支持数组格式和包含entries键的字典格式
        items = raw if isinstance(raw, list) else raw.get("entries", raw.get("catalog", []))
        for idx, item in enumerate(items):
            try:
                entry = CatalogEntry(
                    code=item["code"],
                    name=item["name"],
                    version=item["version"],
                    effective_date=item["effective_date"],
                    status=item["status"],
                )
                entries.append(entry)
            except KeyError as e:
                raise IntakeParseError(f"Missing required field in catalog entry {idx}: {e}")
        return entries


class HisDrugSnapshotParser:
    """HIS药品字典解析器"""

    def parse_his_snapshot(self, path: Path) -> List[HisDrugEntry]:
        """解析HIS药品字典快照JSON文件"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return self.parse_his_json(data)
        except json.JSONDecodeError as e:
            raise IntakeParseError(f"Invalid JSON in HIS snapshot file: {e}")
        except Exception as e:
            raise IntakeParseError(f"Failed to read HIS snapshot file: {e}")

    def parse_his_json(self, raw: dict) -> List[HisDrugEntry]:
        """解析HIS药品字典JSON数据"""
        entries = []
        items = raw if isinstance(raw, list) else raw.get("entries", raw.get("drugs", []))
        for idx, item in enumerate(items):
            try:
                entry = HisDrugEntry(
                    code=item["code"],
                    name=item["name"],
                    catalog_code=item["catalog_code"],
                    version=item["version"],
                    department=item["department"],
                )
                entries.append(entry)
            except KeyError as e:
                raise IntakeParseError(f"Missing required field in HIS entry {idx}: {e}")
        return entries


class LisMappingParser:
    """LIS检验项目关联解析器"""

    def parse_lis_mapping(self, path: Path) -> List[LisMappingEntry]:
        """解析LIS关联表JSON文件"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return self.parse_lis_json(data)
        except json.JSONDecodeError as e:
            raise IntakeParseError(f"Invalid JSON in LIS mapping file: {e}")
        except Exception as e:
            raise IntakeParseError(f"Failed to read LIS mapping file: {e}")

    def parse_lis_json(self, raw: dict) -> List[LisMappingEntry]:
        """解析LIS关联表JSON数据"""
        entries = []
        items = raw if isinstance(raw, list) else raw.get("entries", raw.get("mappings", []))
        for idx, item in enumerate(items):
            try:
                entry = LisMappingEntry(
                    lis_code=item["lis_code"],
                    lis_name=item["lis_name"],
                    catalog_code=item["catalog_code"],
                    mapping_version=item["mapping_version"],
                )
                entries.append(entry)
            except KeyError as e:
                raise IntakeParseError(f"Missing required field in LIS entry {idx}: {e}")
        return entries


class IntakeCoordinator:
    """数据摄入协调器"""

    def __init__(self):
        self.catalog_parser = NationalCatalogParser()
        self.his_parser = HisDrugSnapshotParser()
        self.lis_parser = LisMappingParser()

    def intake(
        self,
        catalog_path: Optional[Path] = None,
        his_snapshot_path: Optional[Path] = None,
        lis_mapping_path: Optional[Path] = None,
    ) -> IntakeResult:
        """
        协调三种数据源的摄入
        返回 IntakeResult，含 catalog_entries/his_entries/lis_entries/parse_errors
        """
        result = IntakeResult()

        if catalog_path:
            try:
                result.catalog_entries = self.catalog_parser.parse_catalog_file(catalog_path)
            except IntakeParseError as e:
                result.parse_errors.append({"source": "catalog", "error": str(e)})

        if his_snapshot_path:
            try:
                result.his_entries = self.his_parser.parse_his_snapshot(his_snapshot_path)
            except IntakeParseError as e:
                result.parse_errors.append({"source": "his", "error": str(e)})

        if lis_mapping_path:
            try:
                result.lis_entries = self.lis_parser.parse_lis_mapping(lis_mapping_path)
            except IntakeParseError as e:
                result.parse_errors.append({"source": "lis", "error": str(e)})

        return result


class IntakeParseError(Exception):
    """摄入解析错误"""
    pass