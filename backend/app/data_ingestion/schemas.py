from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


Severity = Literal["info", "warning", "critical"]
Availability = Literal["ok", "no_record", "no_sensor"]


class StandardizeRequest(BaseModel):
    import_id: str
    site: str | None = Field(default=None, max_length=64, pattern=r"^[^\x00-\x1f]+$")


class Bookmark(BaseModel):
    revision: str
    start: datetime
    end: datetime
    timestamp: datetime
    saved_at: datetime


class ImportManifest(BaseModel):
    site: str = "未分配"
    revision: str | None = None
    record_count: int | None = None
    first_sample: datetime | None = None
    last_sample: datetime | None = None
    audit_checksums: dict[str, str] = Field(default_factory=dict)
    checksums: dict[str, str] = Field(default_factory=dict)
    import_id: str
    original_filename: str
    stored_filename: str
    sha256: str
    size_bytes: int
    imported_at: datetime
    status: Literal["uploaded", "mapped", "audited", "standardized", "deleted"] = "uploaded"
    mapping_version: str = "v2.1.0"
    conversion_version: str = "v2.1.0"
    plant_config_id: str = "demo-virtual-plant-v1"
    sheets: list[str] = Field(default_factory=list)
    selected_sheet: str | None = None
    header_rows: int = 1
    timestamp_column: str | None = None
    timezone: str = "Asia/Shanghai"
    source_classification: Literal["UNVERIFIED_UPLOAD", "DEIDENTIFIED_DEMO"] = "UNVERIFIED_UPLOAD"
    raw_preserved: bool = True
    audit_grade: str | None = None


class PreviewRequest(BaseModel):
    import_id: str
    sheet_name: str | None = None
    header_rows: int = Field(default=1, ge=1, le=2)
    rows: int = Field(default=12, ge=1, le=100)


class SheetPreview(BaseModel):
    import_id: str
    sheet_name: str
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int
    sheets: list[str]
    header_rows: int


class ColumnMapping(BaseModel):
    source_column: str
    standard_tag: str | None = None
    unit_id: str | None = None
    equipment_id: str | None = None
    source_unit: str | None = None
    standard_unit: str | None = None
    value_type: Literal["numeric", "status", "text", "timestamp"] = "numeric"
    confidence: float = Field(default=0, ge=0, le=1)


class DetectRequest(BaseModel):
    import_id: str
    sheet_name: str | None = None
    header_rows: int = Field(default=1, ge=1, le=2)


class DetectResponse(BaseModel):
    import_id: str
    sheet_name: str
    layout: Literal["wide", "long", "unknown"]
    timestamp_column: str | None
    columns: list[str]
    mappings: list[ColumnMapping]
    missing_fields: list[str]
    supported_timezones: list[str] = ["Asia/Shanghai", "UTC", "Asia/Hong_Kong"]


class MappingRequest(BaseModel):
    import_id: str
    sheet_name: str | None = None
    header_rows: int = Field(default=1, ge=1, le=2)
    timestamp_column: str
    timezone: str = "Asia/Shanghai"
    mappings: list[ColumnMapping]
    mapping_name: str | None = Field(default=None, max_length=80)


class MappingResponse(BaseModel):
    import_id: str
    saved: bool
    mapping_version: str
    reusable_mapping_path: str | None = None
    mapped_fields: list[str]
    missing_fields: list[str]


class ImportRequest(BaseModel):
    import_id: str


class TransformationRecord(BaseModel):
    operation: str
    original_values: list[Any] = Field(default_factory=list)
    method: str
    reason: str
    affected_rows: int
    reversible: bool
    data_quality: str


class NormalizedRecord(BaseModel):
    gateway_first_seen: datetime | None = None
    source_tag: str | None = None
    source_unit: str | None = None

    @property
    def point_key(self) -> tuple[str, str, str, str, str]:
        return (self.unit_id, self.standard_tag, self.equipment_id or "",
                self.sensor_location or "", self.source_tag or "")

    timestamp: datetime
    unit_id: str
    standard_tag: str
    value: float | None = None
    status_value: str | None = None
    unit: str | None = None
    quality_code: str = "UNKNOWN"
    source_row: int
    original_value: Any = None
    equipment_id: str | None = None
    sensor_location: str | None = None
    indoor_outdoor: str | None = None
    ventilation_condition: str | None = None


class QuarantineRecord(BaseModel):
    source_row: int
    reason: str
    raw: dict[str, Any]


class AuditIssue(BaseModel):
    code: str
    severity: Severity
    message: str
    count: int
    rows: list[int] = Field(default_factory=list)
    timestamps: list[datetime] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class AlignmentReport(BaseModel):
    before_methane_records: int
    before_scada_records: int
    after_records: int
    matched_records: int
    unmatched_records: list[dict[str, Any]]
    alignment_success_rate: float
    max_allowed_time_difference_s: float
    nearest_time_differences_s: list[float]
    median_signed_time_difference_s: float | None = None
    clock_offset_hint: str


class MethanePrerequisites(BaseModel):
    data_complete: bool
    calculation_allowed: bool
    missing_fields: list[str]
    reasons: list[str]
    formula_reference: str | None = None
    formula_status: str = "awaiting_source"


class QualityReport(BaseModel):
    import_id: str
    generated_at: datetime
    grade: Literal["A", "B", "C", "D"]
    total_source_rows: int
    normalized_records: int
    quarantined_rows: int
    timestamp_parse_rate: float
    duplicate_timestamps: int
    out_of_order_timestamps: int
    sampling_interval_seconds: dict[str, int]
    missing_rate: float
    continuous_missing_periods: list[dict[str, Any]]
    constant_segments: list[dict[str, Any]]
    out_of_range_values: int
    spike_values: int
    quality_code_distribution: dict[str, int]
    unit_conflicts: list[dict[str, Any]]
    dimension_errors: list[dict[str, Any]]
    unmapped_units: list[dict[str, Any]]
    missing_fields: list[str]
    issues: list[AuditIssue]
    transformations: list[TransformationRecord]
    methane_alignment: AlignmentReport | None = None
    methane_prerequisites: MethanePrerequisites
    replay_anomaly_timestamps: list[datetime]
    interpolation_applied: bool = False
    abnormal_values_deleted: bool = False
    missing_values_filled_with_zero: bool = False


class StandardizeResponse(BaseModel):
    import_id: str
    standardized_records: int
    output_path: str
    audit_report_path: str
    grade: str
    ready_for_replay: bool


class SheetsResponse(BaseModel):
    import_id: str
    sheets: list[str]


class DeleteResponse(BaseModel):
    import_id: str
    deleted: bool = True


class ConversionPreviewResponse(BaseModel):
    import_id: str
    records: list[NormalizedRecord]
    quarantined_rows: int
    transformations: list[TransformationRecord]
    missing_fields: list[str]


class AuditRequest(BaseModel):
    import_id: str
    max_alignment_seconds: float = Field(default=90, ge=0, le=3600)


class ReplaySessionRequest(BaseModel):
    resume: bool = False
    import_id: str
    start: datetime | None = None
    end: datetime | None = None


class ReplaySeekRequest(BaseModel):
    timestamp: datetime | None = None
    index: int | None = Field(default=None, ge=0)


class ReplaySpeedRequest(BaseModel):
    speed: float = Field(ge=0.25, le=60)


class ReplaySessionResponse(BaseModel):
    session_id: str
    import_id: str
    start: datetime
    end: datetime
    record_timestamps: int
    anomaly_timestamps: list[datetime]
