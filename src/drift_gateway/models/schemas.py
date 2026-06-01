"""
Pydantic data models for drift-gateway.
Covers: 医保目录条目、HIS药品字典、LIS关联表、漂移记录、lineage图谱、对齐报告、预警记录、审计链路
"""
from datetime import date, datetime
from typing import Optional, List, Dict, Literal, Any
from pydantic import BaseModel, Field


class CatalogEntry(BaseModel):
    """医保目录条目"""
    code: str = Field(..., description="医保编码")
    name: str = Field(..., description="名称")
    version: str = Field(..., description="版本号")
    effective_date: date = Field(..., description="生效日期")
    status: Literal["active", "archived", "pending"] = Field(..., description="状态")


class HisDrugEntry(BaseModel):
    """HIS药品字典条目"""
    code: str = Field(..., description="HIS本地编码")
    name: str = Field(..., description="药品名称")
    catalog_code: str = Field(..., description="对应医保编码")
    version: str = Field(..., description="版本号")
    department: str = Field(..., description="科室")


class LisMappingEntry(BaseModel):
    """LIS检验项目关联"""
    lis_code: str = Field(..., description="LIS编码")
    lis_name: str = Field(..., description="LIS名称")
    catalog_code: str = Field(..., description="医保编码映射")
    mapping_version: str = Field(..., description="映射版本")


class DriftRecord(BaseModel):
    """漂移记录"""
    drift_type: Literal["added", "removed", "modified"] = Field(..., description="漂移类型")
    code: str = Field(..., description="编码")
    his_value: Optional[Any] = Field(None, description="HIS值")
    catalog_value: Optional[Any] = Field(None, description="医保目录值")
    level: Literal["critical", "warning", "info"] = Field(..., description="级别")
    detected_at: datetime = Field(default_factory=datetime.now, description="检测时间")


class LineageNode(BaseModel):
    """lineage图谱节点"""
    node_id: str = Field(..., description="节点ID")
    code: str = Field(..., description="编码")
    version: str = Field(..., description="版本")
    source: Literal["catalog", "his", "lis"] = Field(..., description="来源")
    timestamp: datetime = Field(default_factory=datetime.now, description="时间戳")
    parent_node_id: Optional[str] = Field(None, description="父节点ID")


class AlignmentReport(BaseModel):
    """对齐状态报告"""
    report_id: str = Field(..., description="报告ID")
    generated_at: datetime = Field(default_factory=datetime.now, description="生成时间")
    total_codes: int = Field(..., description="总编码数")
    drift_count: int = Field(..., description="漂移数量")
    drift_records: List[DriftRecord] = Field(default_factory=list, description="漂移记录列表")
    summary: Dict[str, int] = Field(default_factory=dict, description="汇总")


class AlertRecord(BaseModel):
    """预警记录JSONL"""
    alert_id: str = Field(..., description="预警ID")
    drift_record: DriftRecord = Field(..., description="关联漂移记录")
    triggered_at: datetime = Field(default_factory=datetime.now, description="触发时间")
    acknowledged: bool = Field(default=False, description="是否已确认")


class AuditEntry(BaseModel):
    """审计链路JSONL"""
    entry_id: str = Field(..., description="条目ID")
    operation: str = Field(..., description="操作")
    code: str = Field(..., description="编码")
    version: str = Field(..., description="版本")
    operator: str = Field(..., description="操作者")
    timestamp: datetime = Field(default_factory=datetime.now, description="时间戳")
    ip_address: Optional[str] = Field(None, description="IP地址")
    details: Optional[Dict[str, Any]] = Field(None, description="详细信息")


class InvestigationReport(BaseModel):
    """飞检调查报告"""
    report_id: str = Field(..., description="报告ID")
    drift_record: DriftRecord = Field(..., description="关联漂移记录")
    generated_at: datetime = Field(default_factory=datetime.now, description="生成时间")
    nodes: List[LineageNode] = Field(default_factory=list, description="血缘节点列表")
    conclusion: str = Field(..., description="调查结论")


class LineageReport(BaseModel):
    """Lineage报告"""
    report_id: str = Field(..., description="报告ID")
    code: str = Field(..., description="编码")
    generated_at: datetime = Field(default_factory=datetime.now, description="生成时间")
    nodes: List[LineageNode] = Field(default_factory=list, description="血缘节点列表")
    format: Literal["json", "html", "csv"] = Field(default="json", description="输出格式")


class LineageGraph(BaseModel):
    """Lineage图"""
    nodes: List[LineageNode] = Field(default_factory=list, description="节点列表")
    edges: List[Dict[str, str]] = Field(default_factory=list, description="边列表")


class PaginatedResult(BaseModel):
    """分页结果"""
    total: int = Field(..., description="总记录数")
    page: int = Field(..., description="当前页码")
    page_size: int = Field(..., description="每页记录数")
    total_pages: int = Field(..., description="总页数")
    items: List[Any] = Field(default_factory=list, description="当前页数据")