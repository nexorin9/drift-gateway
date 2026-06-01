"""
Tests for M1 数据接入层 intake.py
"""
import pytest
import json
import tempfile
from pathlib import Path
from datetime import date

from drift_gateway.core.intake import (
    NationalCatalogParser,
    HisDrugSnapshotParser,
    LisMappingParser,
    IntakeCoordinator,
    IntakeParseError,
)


class TestNationalCatalogParser:
    """测试医保目录解析器"""

    def test_parse_catalog_file_array_format(self, tmp_path):
        """测试解析数组格式的医保目录"""
        catalog_data = [
            {
                "code": "XGYBT001",
                "name": "阿司匹林肠溶片",
                "version": "20240101",
                "effective_date": "2024-01-01",
                "status": "active",
            },
            {
                "code": "XGYBT002",
                "name": "布洛芬缓释胶囊",
                "version": "20240101",
                "effective_date": "2024-01-01",
                "status": "archived",
            },
        ]
        f = tmp_path / "catalog.json"
        f.write_text(json.dumps(catalog_data))

        parser = NationalCatalogParser()
        entries = parser.parse_catalog_file(f)

        assert len(entries) == 2
        assert entries[0].code == "XGYBT001"
        assert entries[0].name == "阿司匹林肠溶片"
        assert entries[0].status == "active"
        assert entries[1].status == "archived"

    def test_parse_catalog_file_dict_format(self, tmp_path):
        """测试解析字典格式（含entries键）"""
        catalog_data = {
            "entries": [
                {
                    "code": "XGYBT003",
                    "name": "头孢克肟分散片",
                    "version": "20240301",
                    "effective_date": "2024-03-01",
                    "status": "pending",
                }
            ]
        }
        f = tmp_path / "catalog.json"
        f.write_text(json.dumps(catalog_data))

        parser = NationalCatalogParser()
        entries = parser.parse_catalog_file(f)

        assert len(entries) == 1
        assert entries[0].code == "XGYBT003"
        assert entries[0].status == "pending"

    def test_parse_catalog_invalid_json(self, tmp_path):
        """测试解析无效JSON"""
        f = tmp_path / "invalid.json"
        f.write_text("{ invalid }")

        parser = NationalCatalogParser()
        with pytest.raises(IntakeParseError, match="Invalid JSON"):
            parser.parse_catalog_file(f)

    def test_parse_catalog_missing_field(self, tmp_path):
        """测试解析缺少必填字段"""
        catalog_data = [
            {
                "code": "XGYBT001",
                # missing name
                "version": "20240101",
                "effective_date": "2024-01-01",
                "status": "active",
            }
        ]
        f = tmp_path / "catalog.json"
        f.write_text(json.dumps(catalog_data))

        parser = NationalCatalogParser()
        with pytest.raises(IntakeParseError, match="Missing required field"):
            parser.parse_catalog_file(f)


class TestHisDrugSnapshotParser:
    """测试HIS药品字典解析器"""

    def test_parse_his_snapshot(self, tmp_path):
        """测试解析HIS快照"""
        his_data = [
            {
                "code": "HIS001",
                "name": "阿司匹林肠溶片100mg",
                "catalog_code": "XGYBT001",
                "version": "20240101",
                "department": "内科",
            }
        ]
        f = tmp_path / "his_snapshot.json"
        f.write_text(json.dumps(his_data))

        parser = HisDrugSnapshotParser()
        entries = parser.parse_his_snapshot(f)

        assert len(entries) == 1
        assert entries[0].code == "HIS001"
        assert entries[0].catalog_code == "XGYBT001"
        assert entries[0].department == "内科"

    def test_parse_his_invalid_json(self, tmp_path):
        """测试解析无效JSON"""
        f = tmp_path / "invalid.json"
        f.write_text("not json")

        parser = HisDrugSnapshotParser()
        with pytest.raises(IntakeParseError, match="Invalid JSON"):
            parser.parse_his_snapshot(f)


class TestLisMappingParser:
    """测试LIS关联表解析器"""

    def test_parse_lis_mapping(self, tmp_path):
        """测试解析LIS关联表"""
        lis_data = [
            {
                "lis_code": "LIS001",
                "lis_name": "肝功能组合",
                "catalog_code": "XGYBT004",
                "mapping_version": "20240101",
            }
        ]
        f = tmp_path / "lis_mapping.json"
        f.write_text(json.dumps(lis_data))

        parser = LisMappingParser()
        entries = parser.parse_lis_mapping(f)

        assert len(entries) == 1
        assert entries[0].lis_code == "LIS001"
        assert entries[0].catalog_code == "XGYBT004"


class TestIntakeCoordinator:
    """测试摄入协调器"""

    def test_intake_all_sources(self, tmp_path):
        """测试三种数据源同时摄入"""
        # 创建临时文件
        catalog_data = [
            {
                "code": "XGYBT001",
                "name": "阿司匹林",
                "version": "20240101",
                "effective_date": "2024-01-01",
                "status": "active",
            }
        ]
        his_data = [
            {
                "code": "HIS001",
                "name": "阿司匹林100mg",
                "catalog_code": "XGYBT001",
                "version": "20240101",
                "department": "内科",
            }
        ]
        lis_data = [
            {
                "lis_code": "LIS001",
                "lis_name": "血常规",
                "catalog_code": "XGYBT001",
                "mapping_version": "20240101",
            }
        ]

        catalog_file = tmp_path / "catalog.json"
        catalog_file.write_text(json.dumps(catalog_data))
        his_file = tmp_path / "his.json"
        his_file.write_text(json.dumps(his_data))
        lis_file = tmp_path / "lis.json"
        lis_file.write_text(json.dumps(lis_data))

        coordinator = IntakeCoordinator()
        result = coordinator.intake(catalog_file, his_file, lis_file)

        assert len(result.catalog_entries) == 1
        assert len(result.his_entries) == 1
        assert len(result.lis_entries) == 1
        assert len(result.parse_errors) == 0

    def test_intake_partial_sources(self, tmp_path):
        """测试部分数据源摄入"""
        catalog_data = [
            {
                "code": "XGYBT001",
                "name": "阿司匹林",
                "version": "20240101",
                "effective_date": "2024-01-01",
                "status": "active",
            }
        ]
        catalog_file = tmp_path / "catalog.json"
        catalog_file.write_text(json.dumps(catalog_data))

        coordinator = IntakeCoordinator()
        result = coordinator.intake(catalog_path=catalog_file)

        assert len(result.catalog_entries) == 1
        assert len(result.his_entries) == 0
        assert len(result.lis_entries) == 0

    def test_intake_error_handling(self, tmp_path):
        """测试错误处理"""
        invalid_file = tmp_path / "invalid.json"
        invalid_file.write_text("{ invalid }")

        coordinator = IntakeCoordinator()
        result = coordinator.intake(catalog_path=invalid_file)

        assert len(result.catalog_entries) == 0
        assert len(result.parse_errors) == 1
        assert result.parse_errors[0]["source"] == "catalog"