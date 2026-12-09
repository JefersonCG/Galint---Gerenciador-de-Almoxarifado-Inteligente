"""SQLAlchemy models mirroring the legacy schema."""
from __future__ import annotations

from datetime import date, datetime, time as dt_time, timedelta

from flask_login import UserMixin
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, DateTime, Enum, Float, ForeignKey, Integer, String, Text, Time, UniqueConstraint, func, inspect as sa_inspect
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, backref, mapped_column, relationship, validates
from sqlalchemy.types import TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db
from .utils.time_service import TimeService


_BALANCE_ZERO_TOLERANCE = 1e-6


class InventoryCategory(db.Model):
    __tablename__ = "inventory_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nome: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ativa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    sistema: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    criada_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    atualizada_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=TimeService.now_db,
        onupdate=TimeService.now_db,
    )

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "nome": self.nome,
            "descricao": self.descricao,
            "ordem": self.ordem,
            "ativa": bool(self.ativa),
            "sistema": bool(self.sistema),
            "criada_por": self.criada_por,
            "atualizada_por": self.atualizada_por,
            "criado_em": self.criado_em.isoformat() if self.criado_em else None,
            "atualizado_em": self.atualizado_em.isoformat() if self.atualizado_em else None,
        }


class CondominiumBuilding(db.Model):
    __tablename__ = "condominium_buildings"
    __table_args__ = (
        UniqueConstraint("code", name="uq_condominium_buildings_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    floor_start: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    floor_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    units_per_floor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_suffix_start: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    suffix_width: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    numbering_mode: Mapped[str] = mapped_column(String(30), nullable=False, default="floor_suffix")
    custom_units_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    updated_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    units: Mapped[list["CondominiumUnit"]] = relationship(
        "CondominiumUnit",
        back_populates="building",
        cascade="all, delete-orphan",
        order_by="CondominiumUnit.floor_number.desc(), CondominiumUnit.position.asc(), CondominiumUnit.number.asc()",
    )
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])

    def display_name(self) -> str:
        code = (self.code or "").strip()
        name = (self.name or "").strip()
        return f"{code} - {name}" if code else name


class CondominiumUnit(db.Model):
    __tablename__ = "condominium_units"
    __table_args__ = (
        UniqueConstraint("building_id", "number", name="uq_condominium_units_building_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("condominium_buildings.id", ondelete="CASCADE"), nullable=False, index=True)
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    floor_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="vago", index=True)
    unit_type: Mapped[str] = mapped_column(String(30), nullable=False, default="residencial")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    building: Mapped[CondominiumBuilding] = relationship("CondominiumBuilding", back_populates="units")
    owners: Mapped[list["CondominiumOwner"]] = relationship("CondominiumOwner", back_populates="unit", order_by="CondominiumOwner.full_name.asc()")

    def full_label(self) -> str:
        building_name = self.building.display_name() if self.building else "Bloco"
        return f"{building_name} / Unidade {self.number}"


class CondominiumOwner(db.Model):
    __tablename__ = "condominium_owners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_units.id", ondelete="SET NULL"), nullable=True, index=True)
    relationship_type: Mapped[str] = mapped_column(String(30), nullable=False, default="proprietario", index=True)
    person_type: Mapped[str] = mapped_column(String(20), nullable=False, default="fisica")
    full_name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    document_number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    rg: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cnh: Mapped[str | None] = mapped_column(String(32), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    correspondence_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)
    occupancy_status: Mapped[str] = mapped_column(String(30), nullable=False, default="nao_informado")
    photo_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    registry_data_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    attachment_checklist_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    lgpd_authorized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    updated_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    unit: Mapped[CondominiumUnit | None] = relationship("CondominiumUnit", back_populates="owners")
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])


class CondominiumScheduleEvent(db.Model):
    __tablename__ = "condominium_schedule_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[dt_time | None] = mapped_column(Time, nullable=True)
    end_time: Mapped[dt_time | None] = mapped_column(Time, nullable=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, default="compromisso", index=True)
    scope: Mapped[str] = mapped_column(String(40), nullable=False, default="administracao", index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="agendado", index=True)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="normal")
    building_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_buildings.id", ondelete="SET NULL"), nullable=True, index=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_units.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_owners.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    notify_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reminder_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    notification_acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    updated_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    building: Mapped[CondominiumBuilding | None] = relationship("CondominiumBuilding")
    unit: Mapped[CondominiumUnit | None] = relationship("CondominiumUnit")
    owner: Mapped[CondominiumOwner | None] = relationship("CondominiumOwner")
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])

    def time_label(self) -> str:
        start = self.start_time.strftime("%H:%M") if self.start_time else "Dia todo"
        if self.end_time:
            return f"{start} - {self.end_time.strftime('%H:%M')}"
        return start

    def related_label(self) -> str:
        if self.unit:
            return self.unit.full_label()
        if self.building:
            return self.building.display_name()
        return "Condomínio"


class ServiceCompany(db.Model):
    __tablename__ = "service_companies"
    __table_args__ = (
        UniqueConstraint("cnpj", name="uq_service_companies_cnpj"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    corporate_name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    trade_name: Mapped[str | None] = mapped_column(String(180), nullable=True, index=True)
    cnpj: Mapped[str] = mapped_column(String(18), nullable=False, index=True)
    state_registration: Mapped[str | None] = mapped_column(String(40), nullable=True)
    municipal_registration: Mapped[str | None] = mapped_column(String(40), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    whatsapp: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    legal_representative_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    legal_representative_cpf: Mapped[str | None] = mapped_column(String(18), nullable=True)
    contract_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_end_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    service_types_json: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    documents_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    monthly_contract_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    lgpd_authorized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    updated_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    employees: Mapped[list["ServiceProviderEmployee"]] = relationship(
        "ServiceProviderEmployee",
        back_populates="company",
        cascade="all, delete-orphan",
        order_by="ServiceProviderEmployee.full_name.asc()",
    )
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])

    def display_name(self) -> str:
        trade_name = (self.trade_name or "").strip()
        corporate_name = (self.corporate_name or "").strip()
        return trade_name or corporate_name


class ServiceProviderEmployee(db.Model):
    __tablename__ = "service_provider_employees"
    __table_args__ = (
        UniqueConstraint("cpf", name="uq_service_provider_employees_cpf"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("service_companies.id", ondelete="CASCADE"), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    cpf: Mapped[str] = mapped_column(String(18), nullable=False, index=True)
    rg: Mapped[str | None] = mapped_column(String(32), nullable=True)
    role: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    vehicle_plate: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    recurring_days_json: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    usual_schedule: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    lgpd_authorized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    updated_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    company: Mapped[ServiceCompany] = relationship("ServiceCompany", back_populates="employees")
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])


class CondominiumAuditLog(db.Model):
    __tablename__ = "condominium_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    actor_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    details_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    actor: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[actor_matricula])

    def actor_label(self) -> str:
        if self.actor:
            return str(getattr(self.actor, "nome", None) or self.actor_matricula or "Sistema")
        return self.actor_matricula or "Sistema"


class CondominiumAccessLog(db.Model):
    __tablename__ = "condominium_access_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    direction: Mapped[str] = mapped_column(String(20), nullable=False, default="entrada", index=True)
    access_status: Mapped[str] = mapped_column(String(24), nullable=False, default="liberado", index=True)
    person_type: Mapped[str] = mapped_column(String(30), nullable=False, default="visitante", index=True)
    person_name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    document_number: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    vehicle_plate: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    purpose: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_units.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_owners.id", ondelete="SET NULL"), nullable=True, index=True)
    service_company_id: Mapped[int | None] = mapped_column(ForeignKey("service_companies.id", ondelete="SET NULL"), nullable=True, index=True)
    service_employee_id: Mapped[int | None] = mapped_column(ForeignKey("service_provider_employees.id", ondelete="SET NULL"), nullable=True, index=True)
    authorized_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    unit: Mapped[CondominiumUnit | None] = relationship("CondominiumUnit")
    owner: Mapped[CondominiumOwner | None] = relationship("CondominiumOwner")
    service_company: Mapped[ServiceCompany | None] = relationship("ServiceCompany")
    service_employee: Mapped[ServiceProviderEmployee | None] = relationship("ServiceProviderEmployee")
    authorized_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[authorized_by_matricula])

    def direction_label(self) -> str:
        return "Saida" if self.direction == "saida" else "Entrada"

    def status_label(self) -> str:
        labels = {"liberado": "Liberado", "bloqueado": "Bloqueado", "observacao": "Observacao"}
        return labels.get(self.access_status, "Liberado")


class CondominiumMaintenanceTicket(db.Model):
    __tablename__ = "condominium_maintenance_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="manutencao", index=True)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="normal", index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="aberto", index=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_units.id", ondelete="SET NULL"), nullable=True, index=True)
    building_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_buildings.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_owners.id", ondelete="SET NULL"), nullable=True, index=True)
    service_company_id: Mapped[int | None] = mapped_column(ForeignKey("service_companies.id", ondelete="SET NULL"), nullable=True, index=True)
    service_employee_id: Mapped[int | None] = mapped_column(ForeignKey("service_provider_employees.id", ondelete="SET NULL"), nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    updated_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)

    unit: Mapped[CondominiumUnit | None] = relationship("CondominiumUnit")
    building: Mapped[CondominiumBuilding | None] = relationship("CondominiumBuilding")
    owner: Mapped[CondominiumOwner | None] = relationship("CondominiumOwner")
    service_company: Mapped[ServiceCompany | None] = relationship("ServiceCompany")
    service_employee: Mapped[ServiceProviderEmployee | None] = relationship("ServiceProviderEmployee")
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])

    def status_label(self) -> str:
        labels = {
            "aberto": "Aberto",
            "em_andamento": "Em andamento",
            "aguardando": "Aguardando",
            "concluido": "Concluido",
            "cancelado": "Cancelado",
        }
        return labels.get(self.status, "Aberto")


class CondominiumPackageLog(db.Model):
    __tablename__ = "condominium_package_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    stored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="recebido", index=True)
    recipient_name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    tracking_code: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    carrier: Mapped[str | None] = mapped_column(String(80), nullable=True)
    package_type: Mapped[str] = mapped_column(String(40), nullable=False, default="encomenda", index=True)
    storage_location: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    delivered_to: Mapped[str | None] = mapped_column(String(180), nullable=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_units.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_owners.id", ondelete="SET NULL"), nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    stored_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    notified_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    delivered_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)

    unit: Mapped[CondominiumUnit | None] = relationship("CondominiumUnit")
    owner: Mapped[CondominiumOwner | None] = relationship("CondominiumOwner")
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    stored_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[stored_by_matricula])
    notified_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[notified_by_matricula])
    delivered_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[delivered_by_matricula])

    def status_label(self) -> str:
        labels = {"recebido": "Recebido", "armazenado": "Armazenado", "notificado": "Notificado", "retirado": "Retirado", "devolvido": "Devolvido"}
        return labels.get(self.status, "Recebido")


class CondominiumResidentRequest(db.Model):
    __tablename__ = "condominium_resident_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    request_type: Mapped[str] = mapped_column(String(40), nullable=False, default="atualizacao_cadastral", index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="novo", index=True)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="normal", index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_data_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_units.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("condominium_owners.id", ondelete="SET NULL"), nullable=True, index=True)
    handled_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    response_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)

    unit: Mapped[CondominiumUnit | None] = relationship("CondominiumUnit")
    owner: Mapped[CondominiumOwner | None] = relationship("CondominiumOwner")
    handled_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[handled_by_matricula])

    def status_label(self) -> str:
        labels = {"novo": "Novo", "em_analise": "Em analise", "resolvido": "Resolvido", "recusado": "Recusado"}
        return labels.get(self.status, "Novo")

    def request_type_label(self) -> str:
        labels = {
            "atualizacao_cadastral": "Atualizacao cadastral",
            "documento": "Documento",
            "manutencao": "Manutencao",
            "mensageria": "Mensageria",
            "outro": "Outro",
        }
        return labels.get(self.request_type, "Solicitacao")


class Item(db.Model):
    __tablename__ = "itens"

    codigo_item: Mapped[str] = mapped_column(String, primary_key=True)
    descricao: Mapped[str] = mapped_column(String, nullable=False)
    unidade: Mapped[str | None] = mapped_column(String, nullable=True, default="Unidade")
    localizacao: Mapped[str | None] = mapped_column(String, nullable=True)
    setor: Mapped[str] = mapped_column(String, nullable=False)
    estoque_minimo: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    nota_fiscal: Mapped[str | None] = mapped_column(String, nullable=True)
    categoria: Mapped[str] = mapped_column(String, nullable=False, default="Material Elétrico")
    marca: Mapped[str | None] = mapped_column(String, nullable=True)
    ean: Mapped[str | None] = mapped_column(String(14), nullable=True)
    numero_serie: Mapped[str | None] = mapped_column(String, nullable=True)
    modelo: Mapped[str | None] = mapped_column(String, nullable=True)
    
    # Campos de rastreabilidade
    data_entrada: Mapped[date | None] = mapped_column(Date, nullable=True, default=lambda: TimeService.now_db().date(), server_default=func.now())
    lote: Mapped[str | None] = mapped_column(String(50), nullable=True)
    data_fabricacao: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_validade: Mapped[date | None] = mapped_column(Date, nullable=True)
    
    # Campos de unidade dinâmica (antigos)
    tipo_embalagem: Mapped[str | None] = mapped_column(String(20), nullable=True)
    grandeza_referencia: Mapped[float | None] = mapped_column(Float, nullable=True)
    densidade: Mapped[float | None] = mapped_column(Float, nullable=True)
    litros_por_embalagem: Mapped[float | None] = mapped_column(Float, nullable=True)
    
    # Sistema de embalagens (novo)
    tipo_embalagem_novo: Mapped[str | None] = mapped_column(String(20), nullable=True)  # lata, rolo, pacote, caixa, litro, balde, saco, nenhum
    unidades_por_embalagem: Mapped[float | None] = mapped_column(Float, nullable=True)
    estoque_embalagens: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    estoque_unidades_soltas: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    
    # Código de barras
    barcode_image_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    
    # Foto do item
    foto_path: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Financeiro (valores de referência)
    # preco_*_unitario preserva o valor bruto/original informado na origem.
    # preco_*_unitario_base representa o valor normalizado por unidade base interna.
    preco_compra_unitario: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_compra_unitario_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_compra_unidade_preco: Mapped[str | None] = mapped_column(String(30), nullable=True)
    preco_compra_fator_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_compra_fonte: Mapped[str | None] = mapped_column(String(50), nullable=True)
    preco_compra_documento: Mapped[str | None] = mapped_column(String(120), nullable=True)
    preco_compra_chave_acesso: Mapped[str | None] = mapped_column(String(64), nullable=True)
    preco_compra_data_emissao: Mapped[date | None] = mapped_column(Date, nullable=True)
    preco_compra_data_recebimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    preco_compra_atualizado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    preco_compra_atualizado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)

    preco_reposicao_unitario: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_reposicao_unitario_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_reposicao_unidade_preco: Mapped[str | None] = mapped_column(String(30), nullable=True)
    preco_reposicao_fator_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    preco_reposicao_fonte: Mapped[str | None] = mapped_column(String(50), nullable=True)
    preco_reposicao_uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    preco_reposicao_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    preco_reposicao_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    preco_reposicao_atualizado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    preco_reposicao_atualizado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Fluxo de pre-cadastro a partir de documentos fiscais
    pre_cadastro_pendente: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    pre_cadastro_origem: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pre_cadastro_documento_item_id: Mapped[int | None] = mapped_column(ForeignKey("entrada_documento_itens.id_documento_item", ondelete="SET NULL"), nullable=True, index=True)
    pre_cadastro_criado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    pre_cadastro_finalizado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Histórico de Edição
    ultima_edicao_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ultima_edicao_por: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Campos de Equipamento
    voltagem: Mapped[str | None] = mapped_column(String(50), nullable=True)
    amperagem: Mapped[str | None] = mapped_column(String(50), nullable=True)
    local_instalacao: Mapped[str | None] = mapped_column(String(255), nullable=True)

    entradas: Mapped[list[Entrada]] = relationship("Entrada", back_populates="item", cascade="all, delete-orphan")
    saidas: Mapped[list[Saida]] = relationship("Saida", back_populates="item", cascade="all, delete-orphan")
    stock_movements: Mapped[list["StockMovement"]] = relationship(
        "StockMovement",
        back_populates="item",
        cascade="all, delete-orphan",
    )
    stock_balance: Mapped["StockBalance | None"] = relationship(
        "StockBalance",
        back_populates="item",
        uselist=False,
        cascade="all, delete-orphan",
    )
    product_dimensions: Mapped[list["ProductDimension"]] = relationship(
        "ProductDimension",
        back_populates="item",
        cascade="all, delete-orphan",
    )
    product_units: Mapped[list["ProductUnit"]] = relationship(
        "ProductUnit",
        back_populates="item",
        cascade="all, delete-orphan",
    )
    product_unit_conversions: Mapped[list["ProductUnitConversion"]] = relationship(
        "ProductUnitConversion",
        back_populates="item",
        cascade="all, delete-orphan",
    )

    @property
    def codigo(self) -> str:
        return self.codigo_item

    @property
    def saldo(self) -> float:
        return self.get_saldo_fisico_total()

    def to_dict(self, include_balance: bool = False) -> dict[str, object]:
        data = {
            "codigo": self.codigo_item,
            "descricao": self.descricao,
            "unidade": self.unidade,
            "localizacao": self.localizacao,
            "setor": self.setor,
            "marca": self.marca,
            "ean": self.ean,
            "estoque_minimo": self.estoque_minimo,
            "nota_fiscal": self.nota_fiscal,
            "categoria": self.categoria,
            "numero_serie": self.numero_serie,
            "modelo": self.modelo,
            "data_entrada": self.data_entrada.isoformat() if self.data_entrada else None,
            "lote": self.lote,
            "data_fabricacao": self.data_fabricacao.isoformat() if self.data_fabricacao else None,
            "data_validade": self.data_validade.isoformat() if self.data_validade else None,
            "ultima_edicao_em": TimeService.isoformat_utc(self.ultima_edicao_em),
            "ultima_edicao_por": self.ultima_edicao_por,
            "voltagem": self.voltagem,
            "amperagem": self.amperagem,
            "local_instalacao": self.local_instalacao,
            "tipo_embalagem": self.tipo_embalagem,
            "grandeza_referencia": self.grandeza_referencia,
            "densidade": self.densidade,
            "litros_por_embalagem": self.litros_por_embalagem,
            "tipo_embalagem_novo": self.tipo_embalagem_novo,
            "unidades_por_embalagem": self.unidades_por_embalagem,
            "estoque_embalagens": self.estoque_embalagens,
            "estoque_unidades_soltas": self.estoque_unidades_soltas,
            "barcode_image_path": self.barcode_image_path,
            "foto_path": self.foto_path,
            "preco_compra_unitario": self.preco_compra_unitario,
            "preco_compra_unitario_base": self.preco_compra_unitario_base,
            "preco_compra_unidade_preco": self.preco_compra_unidade_preco,
            "preco_compra_fator_base": self.preco_compra_fator_base,
            "preco_compra_fonte": self.preco_compra_fonte,
            "preco_compra_documento": self.preco_compra_documento,
            "preco_compra_chave_acesso": self.preco_compra_chave_acesso,
            "preco_compra_data_emissao": self.preco_compra_data_emissao.isoformat() if self.preco_compra_data_emissao else None,
            "preco_compra_data_recebimento": self.preco_compra_data_recebimento.isoformat() if self.preco_compra_data_recebimento else None,
            "preco_compra_atualizado_em": TimeService.isoformat_utc(self.preco_compra_atualizado_em),
            "preco_compra_atualizado_por": self.preco_compra_atualizado_por,
            "preco_reposicao_unitario": self.preco_reposicao_unitario,
            "preco_reposicao_unitario_base": self.preco_reposicao_unitario_base,
            "preco_reposicao_unidade_preco": self.preco_reposicao_unidade_preco,
            "preco_reposicao_fator_base": self.preco_reposicao_fator_base,
            "preco_reposicao_fonte": self.preco_reposicao_fonte,
            "preco_reposicao_uf": self.preco_reposicao_uf,
            "preco_reposicao_query": self.preco_reposicao_query,
            "preco_reposicao_url": self.preco_reposicao_url,
            "preco_reposicao_atualizado_em": TimeService.isoformat_utc(self.preco_reposicao_atualizado_em),
            "preco_reposicao_atualizado_por": self.preco_reposicao_atualizado_por,
            "pre_cadastro_pendente": bool(self.pre_cadastro_pendente),
            "pre_cadastro_origem": self.pre_cadastro_origem,
            "pre_cadastro_documento_item_id": self.pre_cadastro_documento_item_id,
            "pre_cadastro_criado_em": TimeService.isoformat_utc(self.pre_cadastro_criado_em),
            "pre_cadastro_finalizado_em": TimeService.isoformat_utc(self.pre_cadastro_finalizado_em),
            "product_dimensions": [
                {
                    "dimension": dimension.dimension,
                    "enabled": bool(dimension.enabled),
                }
                for dimension in sorted(self.product_dimensions, key=lambda row: ((row.dimension or ""), row.id or 0))
            ],
            "product_units": [
                {
                    "unit_code": unit.unit_code,
                    "unit_label": unit.unit_label,
                    "dimension": unit.dimension,
                    "is_base": bool(unit.is_base),
                    "active": bool(unit.active),
                }
                for unit in sorted(self.product_units, key=lambda row: (not bool(row.is_base), (row.unit_code or ""), row.id or 0))
            ],
            "product_unit_conversions": [
                {
                    "from_unit": conversion.from_unit,
                    "to_unit": conversion.to_unit,
                    "factor": conversion.factor,
                    "active": bool(conversion.active),
                }
                for conversion in sorted(
                    self.product_unit_conversions,
                    key=lambda row: ((row.from_unit or ""), (row.to_unit or ""), row.id or 0),
                )
            ],
        }
        if include_balance:
            # Para itens com embalagem, o saldo deve refletir o estoque físico (embalagens + soltas).
            data["saldo"] = self.get_saldo_fisico_total()
            data["saldo_display"] = self.get_saldo_fisico_display()
            data["explicacao_saldo"] = self.get_explicacao_saldo()
            try:
                from .services.embalagem_service import EmbalagemService

                has_packaging_state = EmbalagemService.tem_embalagem(self)
            except Exception:
                has_packaging_state = bool(self.tipo_embalagem_novo and self.unidades_por_embalagem)
            if has_packaging_state:
                data["saldo_embalagens"] = self.estoque_embalagens
                data["saldo_unidades_soltas"] = self.estoque_unidades_soltas
        return data
    
    def get_estoque_total_com_embalagens(self) -> float:
        """Calcula o estoque total considerando embalagens + unidades soltas."""
        try:
            from .services.legacy_stock_normalizer import ignore_packaging_metadata_for_stock, resolve_canonical_unit, resolve_packaging_factor

            fator_embalagem = float(resolve_packaging_factor(self) or 0)
            unidade_canonica = str(resolve_canonical_unit(self) or "").strip().lower()
            if unidade_canonica in {"un", "par"} and 0 < fator_embalagem <= 1.0:
                return self.normalize_balance_value(self.get_saldo_atual())
            if self.tipo_embalagem_novo and fator_embalagem > 0 and not ignore_packaging_metadata_for_stock(self):
                total = (self.estoque_embalagens * fator_embalagem) + self.estoque_unidades_soltas
                return self.normalize_balance_value(total)
        except Exception:
            pass
        return self.normalize_balance_value(self.get_saldo_atual())

    @staticmethod
    def normalize_balance_value(value: float | int | None, *, tolerance: float = _BALANCE_ZERO_TOLERANCE) -> float:
        try:
            parsed = float(value or 0.0)
        except (TypeError, ValueError):
            return 0.0
        if abs(parsed) <= tolerance:
            return 0.0
        return parsed

    def get_unidade_interna_display(self) -> str | None:
        """Unidade interna para exibição do total (L/Kg/m/un).

        Obs: não substitui `unidade` (que é a unidade 'de entrada'), apenas define como o total deve ser interpretado.
        """
        try:
            from .services.legacy_stock_normalizer import resolve_canonical_unit, stale_generic_base_unit

            # 07/12/2026: base velha "unidade" num item medido (MANGUEIRA LED ROLO C/100M) mostrava "Total: 250un".
            canonical_unit = stale_generic_base_unit(self) or resolve_canonical_unit(self)
            if canonical_unit == "l":
                return "L"
            if canonical_unit == "kg":
                return "Kg"
            if canonical_unit == "m":
                return "m"
            if canonical_unit == "un":
                return "un"
        except Exception:
            pass

        return self.unidade or None

    def get_saldo_fisico_total(self) -> float:
        """Saldo que deve ser considerado como 'físico' para todo o sistema."""
        try:
            from .services.embalagem_service import EmbalagemService

            if EmbalagemService.tem_embalagem(self) or EmbalagemService.tem_rolo_legacy(self):
                return self.normalize_balance_value(self.get_estoque_total_com_embalagens())
        except Exception:
            pass
        return self.normalize_balance_value(self.get_saldo_atual())

    def _get_operational_packaging_balance_display(self, total: float) -> str | None:
        try:
            from .services.legacy_stock_normalizer import infer_packaging_measure, resolve_canonical_unit, resolve_packaging_factor

            inferred_measure = infer_packaging_measure(self)
            if inferred_measure is None:
                return None

            _, inferred_unit = inferred_measure
            canonical_unit = (resolve_canonical_unit(self) or "").strip().lower()
            if canonical_unit not in {"un", "par"} or inferred_unit not in {"kg", "l", "m"}:
                return None

            packaging_factor = float(resolve_packaging_factor(self) or 0.0)
            if packaging_factor <= 0:
                return None

            operational_total = self.normalize_balance_value(total / packaging_factor)
        except Exception:
            return None

        if abs(operational_total - round(operational_total)) > 1e-6:
            quantity_text = f"{operational_total:.3f}".rstrip("0").rstrip(".")
        else:
            quantity_text = str(int(round(operational_total)))

        if canonical_unit == "par":
            unit_text = "par" if abs(operational_total - 1.0) <= 1e-6 else "pares"
            return f"{quantity_text} {unit_text}"

        unit_text = "unidade" if abs(operational_total - 1.0) <= 1e-6 else "unidades"
        return f"{quantity_text} {unit_text}"

    def get_saldo_fisico_display(self) -> str:
        """Mescla: estoque físico detalhado + total interno (quando aplicável)."""
        total = self.normalize_balance_value(self.get_saldo_fisico_total())
        unidade_total = self.get_unidade_interna_display() or "un"

        try:
            from .services.embalagem_service import EmbalagemService

            if EmbalagemService.tem_embalagem(self) or EmbalagemService.tem_rolo_legacy(self):
                operational_display = self._get_operational_packaging_balance_display(total)
                if operational_display:
                    return operational_display
                fisico = EmbalagemService.formatar_estoque(self)
                # Ex.: "5 latas + 9 Litros | Total: 99L"
                return f"{fisico} | Total: {total:g}{unidade_total}"
        except Exception:
            pass

        # Itens sem embalagem: mantém o padrão simples.
        unit_text = str(self.unidade or "un").strip()
        unit_key = unit_text.lower()
        is_single_unit = abs(total - 1.0) <= 1e-6
        if unit_key in {"un", "unidade", "unidades"}:
            unit_text = "unidade" if is_single_unit else "unidades"
        elif unit_key in {"par", "pares"}:
            unit_text = "par" if is_single_unit else "pares"
        return f"{total:g} {unit_text}"
    
    def get_explicacao_saldo(self) -> str | None:
        """Retorna explicação detalhada do saldo para itens com embalagens."""
        try:
            from .services.embalagem_service import EmbalagemService
            return EmbalagemService.gerar_explicacao_saldo(self)
        except Exception:
            return None
    
    def get_nome_embalagem(self) -> str:
        """Retorna o nome da embalagem no singular."""
        nomes = {
            'lata': 'lata',
            'rolo': 'rolo',
            'pacote': 'pacote',
            'caixa': 'caixa',
            'fardo': 'fardo',
            'litro': 'litro',
            'balde': 'balde',
            'bombona': 'bombona',
            'saco': 'saco'
        }
        return nomes.get(self.tipo_embalagem_novo, 'embalagem')
    
    def get_nome_embalagem_plural(self) -> str:
        """Retorna o nome da embalagem no plural."""
        nomes = {
            'lata': 'latas',
            'rolo': 'rolos',
            'pacote': 'pacotes',
            'caixa': 'caixas',
            'fardo': 'fardos',
            'litro': 'litros',
            'balde': 'baldes',
            'bombona': 'bombonas',
            'saco': 'sacos'
        }
        return nomes.get(self.tipo_embalagem_novo, 'embalagens')

    def get_saldo_atual(self) -> float:
        """Calcula o saldo deste item.

        Observação: o saldo pode ser fracionário (ex.: saídas fracionadas em LATA).
        """
        if not self.codigo_item:
            return 0.0

        from .services.balance_provider import balance_provider

        snapshot = balance_provider.get_balance(self.codigo_item, item=self)
        return self.normalize_balance_value(snapshot.quantity_base)

    @staticmethod
    def get_saldo_total_by_codigo(codigo: str) -> float:
        """Calcula o saldo total de TODOS os lotes com o mesmo código EAN."""
        from .services.balance_provider import balance_provider

        itens = db.session.query(Item).filter(Item.codigo_item == codigo).all()
        total = sum(float(balance_provider.get_balance(item.codigo_item, item=item).quantity_base or 0.0) for item in itens)
        return Item.normalize_balance_value(total)

    @validates("grandeza_referencia", "densidade", "litros_por_embalagem", "unidades_por_embalagem", "estoque_embalagens", "estoque_unidades_soltas")
    def _coerce_float_fields(self, _key: str, value):
        if value in ("", None):
            # Para estoque_embalagens e estoque_unidades_soltas, retorna 0 em vez de None
            if _key in ("estoque_embalagens", "estoque_unidades_soltas"):
                return 0
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            if _key in ("estoque_embalagens", "estoque_unidades_soltas"):
                return 0
            return None


class Usuario(UserMixin, db.Model):
    __tablename__ = "usuarios"

    matricula: Mapped[str] = mapped_column(String, primary_key=True)
    nome: Mapped[str] = mapped_column(String, nullable=False)
    setor: Mapped[str | None] = mapped_column(String, nullable=True)
    cargo: Mapped[str | None] = mapped_column(String, default="")
    senha_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    is_admin: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_standard: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Pode gravar a quantidade contada na conferência física (app e modal do site). Administradores
    # podem sempre; os demais só consultam até o administrador marcar esta caixa (pedido de 21/11/2026).
    pode_ajustar_estoque: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # App só de retirada (26/11/2026): celular da supervisão e zeladoria. A tela inicial do app vira Retirada,
    # Devolução e "Será que temos!?", sem Painel, Configurações nem "Atualizar a base agora".
    app_so_retirada: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Upload NF (09/12/2026, services/cortesia_nf.py): entra só com o NOME pelo "Upload NF" da tela inicial, manda os
    # PDFs das NFs para a página Uploads NFs e navega pelo site só vendo. Administrador não entra assim.
    pode_enviar_nf: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Avatar (09/12/2026, services/avatares.py): caminho dentro de /static de um avatar da galeria; só aparece quando a
    # pessoa não tem foto. Vazio = iniciais.
    avatar: Mapped[str | None] = mapped_column(String(160), nullable=True)
    # Plantão (27/11/2026, services/plantao.py): "07:00" e "19:00"; vazio = sem plantão. O app só entra dentro dele e
    # desloga no fim ("plantonista 12 por 36 … sempre que encerrar essa carga horária o sistema deslogará o usuário").
    plantao_inicio: Mapped[str | None] = mapped_column(String(5), nullable=True)
    plantao_fim: Mapped[str | None] = mapped_column(String(5), nullable=True)
    barcode_token: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    active_session_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # Exclusão do cadastro (02/12/2026, services/colaborador_exclusao.py). Escolha do usuário: "some a pessoa, fica o
    # histórico": o cadastro sai das listas, das buscas e do login, mas a linha fica para as saídas, devoluções e
    # relatórios continuarem com o nome dela (as tabelas de movimento só guardam a matrícula).
    excluido_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    excluido_por: Mapped[str | None] = mapped_column(String(20), nullable=True)

    entradas: Mapped[list[Entrada]] = relationship("Entrada", back_populates="usuario")

    @property
    def excluido(self) -> bool:
        return self.excluido_em is not None

    @classmethod
    def ativos(cls):
        """Consulta só com quem não foi excluído (listas, buscas e login)."""
        return cls.query.filter(cls.excluido_em.is_(None))
    saidas: Mapped[list[Saida]] = relationship("Saida", back_populates="usuario")

    @property
    def id(self) -> str:  # type: ignore[override]
        return self.matricula

    @property
    def admin(self) -> bool:
        return bool(self.is_admin)

    @admin.setter
    def admin(self, value: bool) -> None:
        self.is_admin = 1 if bool(value) else 0

    def set_password(self, senha: str) -> None:
        self.senha_hash = generate_password_hash(senha)

    def check_password(self, senha: str) -> bool:
        if not self.senha_hash:
            return False
        return check_password_hash(self.senha_hash, senha)


class Saida(db.Model):
    __tablename__ = "saidas"

    id_saida: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str | None] = mapped_column(ForeignKey("itens.codigo_item"))
    matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula"))
    data_saida: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    quantidade: Mapped[float] = mapped_column(Float, nullable=False)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    tipo_produto: Mapped[str | None] = mapped_column(String, nullable=True)
    densidade_aplicada: Mapped[float | None] = mapped_column(Float, nullable=True)
    fracao_numerador: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fracao_denominador: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quantidade_total_embalagem: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantidade_retirada_em_litros: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantidade_retirada_em_quilos: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantidade_restante: Mapped[float | None] = mapped_column(Float, nullable=True)
    usou_fracao: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    local_servico: Mapped[str | None] = mapped_column(Text, nullable=True)
    atividade_operacional: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ordem_servico: Mapped[str | None] = mapped_column(String(120), nullable=True)
    centro_custo: Mapped[str | None] = mapped_column(String(120), nullable=True)
    tipo_custodia: Mapped[str] = mapped_column(String(20), nullable=False, default="temporaria")  # temporaria ou permanente

    item: Mapped[Item | None] = relationship("Item", back_populates="saidas")
    usuario: Mapped[Usuario | None] = relationship("Usuario", back_populates="saidas")


class Entrada(db.Model):
    __tablename__ = "entradas"

    id_entrada: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str | None] = mapped_column(ForeignKey("itens.codigo_item"))
    matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula"))
    data_entrada: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    quantidade: Mapped[float] = mapped_column(Float, nullable=False)
    nota_fiscal: Mapped[str | None] = mapped_column(Text, nullable=True)

    item: Mapped[Item | None] = relationship("Item", back_populates="entradas")
    usuario: Mapped[Usuario | None] = relationship("Usuario", back_populates="entradas")


class DocumentoEntradaEstoque(db.Model):
    """Cabeçalho de documentos de entrada (NF, cupom, recibo, etc.)."""
    __tablename__ = "entrada_documentos"

    id_documento: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fornecedor_id: Mapped[int | None] = mapped_column(ForeignKey("finance_fornecedores.id"), nullable=True)
    tipo_documento: Mapped[str] = mapped_column(String(40), nullable=False, default="nf")
    numero_documento: Mapped[str] = mapped_column(String(120), nullable=False)
    data_emissao: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_recebimento: Mapped[date | None] = mapped_column(Date, nullable=True)
    movimenta_estoque: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    chave_acesso: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cnpj_emitente: Mapped[str | None] = mapped_column(String(18), nullable=True)
    fornecedor_nome: Mapped[str | None] = mapped_column(String(200), nullable=True)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_integracao: Mapped[str] = mapped_column(String(40), nullable=False, default="manual")
    mensagem_integracao: Mapped[str | None] = mapped_column(Text, nullable=True)
    imagem_secundaria_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    criado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    fornecedor: Mapped["FinanceSupplier | None"] = relationship("FinanceSupplier")
    itens: Mapped[list["DocumentoEntradaEstoqueItem"]] = relationship(
        "DocumentoEntradaEstoqueItem",
        back_populates="documento",
        cascade="all, delete-orphan",
    )

    def nome_emitente(self) -> str | None:
        if self.fornecedor:
            return self.fornecedor.nome_exibicao()
        return (self.fornecedor_nome or "").strip() or None


class DocumentoEntradaEstoqueItem(db.Model):
    """Itens vinculados a um documento de entrada de estoque."""
    __tablename__ = "entrada_documento_itens"

    id_documento_item: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    documento_id: Mapped[int] = mapped_column(ForeignKey("entrada_documentos.id_documento"), nullable=False)
    entrada_id: Mapped[int | None] = mapped_column(ForeignKey("entradas.id_entrada"), nullable=True)
    codigo_item: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item"), nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    unidade_quantidade: Mapped[str | None] = mapped_column(String(30), nullable=True)
    quantidade_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_unitario: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_unitario_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    unidade_preco: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fator_preco_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    lote: Mapped[str | None] = mapped_column(String(50), nullable=True)
    data_validade: Mapped[date | None] = mapped_column(Date, nullable=True)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Nome e código do produto como vieram na NF (26/11/2026): o item tem o nome do GALINT; a NF, o dela.
    descricao_nf: Mapped[str | None] = mapped_column(String(255), nullable=True)
    codigo_nf: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status_processamento: Mapped[str] = mapped_column(String(30), nullable=False, default="pendente", index=True)
    processado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    erro_processamento: Mapped[str | None] = mapped_column(Text, nullable=True)
    stock_movement_id: Mapped[int | None] = mapped_column(ForeignKey("stock_movements.id", ondelete="SET NULL"), nullable=True, index=True)
    operation_log_id: Mapped[int | None] = mapped_column(ForeignKey("operation_logs.id", ondelete="SET NULL"), nullable=True, index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    documento: Mapped[DocumentoEntradaEstoque] = relationship("DocumentoEntradaEstoque", back_populates="itens")
    entrada: Mapped[Entrada | None] = relationship("Entrada")
    item: Mapped[Item] = relationship("Item", foreign_keys=[codigo_item])
    stock_movement: Mapped["StockMovement | None"] = relationship("StockMovement")
    operation_log: Mapped["OperationLog | None"] = relationship("OperationLog")


class NFeDistributionConfig(db.Model):
    """Configuração sigilosa e cursor NSU da distribuição DF-e da SEFAZ."""
    __tablename__ = "nfe_distribution_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cnpj_destinatario: Mapped[str] = mapped_column(String(14), nullable=False, default="")
    uf_autor: Mapped[str] = mapped_column(String(2), nullable=False, default="")
    ambiente: Mapped[str] = mapped_column(String(12), nullable=False, default="producao")
    certificado_pfx_criptografado: Mapped[str | None] = mapped_column(Text, nullable=True)
    senha_certificado_criptografada: Mapped[str | None] = mapped_column(Text, nullable=True)
    ultimo_nsu: Mapped[str] = mapped_column(String(15), nullable=False, default="0")
    maximo_nsu: Mapped[str] = mapped_column(String(15), nullable=False, default="0")
    consultado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    proxima_consulta_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ultimo_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ultima_mensagem: Mapped[str | None] = mapped_column(Text, nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)


class NFeDistributionDocument(db.Model):
    """NF-e encontrada pela distribuição DF-e, aguardando conferência no GALINT."""
    __tablename__ = "nfe_distribution_documents"
    __table_args__ = (
        UniqueConstraint("cnpj_destinatario", "nsu", name="uq_nfe_distribution_documents_recipient_nsu"),
        UniqueConstraint("chave_acesso", name="uq_nfe_distribution_documents_access_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cnpj_destinatario: Mapped[str] = mapped_column(String(14), nullable=False, index=True)
    nsu: Mapped[str] = mapped_column(String(15), nullable=False)
    schema_documento: Mapped[str] = mapped_column(String(80), nullable=False)
    chave_acesso: Mapped[str] = mapped_column(String(44), nullable=False)
    numero_documento: Mapped[str | None] = mapped_column(String(20), nullable=True)
    serie: Mapped[str | None] = mapped_column(String(5), nullable=True)
    cnpj_emitente: Mapped[str | None] = mapped_column(String(14), nullable=True)
    emitente: Mapped[str | None] = mapped_column(String(200), nullable=True)
    data_emissao: Mapped[date | None] = mapped_column(Date, nullable=True)
    valor_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    resumo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    itens_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    xml_original: Mapped[str] = mapped_column(Text, nullable=False)
    recebido_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)


class NFLeitura(db.Model):
    """NF lida do PDF ou da foto (OCR com Tesseract), aguardando conferência para o pré-cadastro (24/11/2026).

    status: lendo, lida, erro, lancada, arquivada ou descartada. "arquivada" (25/11/2026) = a NF já estava
    no GALINT; o arquivo fica ligado a documento_id como a NF física (ver e imprimir em Documentos
    Fiscais), assim como o de uma leitura "lancada". resultado_json guarda o que o leitor achou
    (cabeçalho, itens com sugestões de item do GALINT, avisos) e, no lançamento, as linhas já lançadas,
    para um lançamento interrompido continuar de onde parou sem duplicar.
    """
    __tablename__ = "nf_leituras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    arquivo_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    arquivo_path: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="lendo", index=True)
    fonte: Mapped[str | None] = mapped_column(String(20), nullable=True)
    mensagem: Mapped[str | None] = mapped_column(Text, nullable=True)
    resultado_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    numero_documento: Mapped[str | None] = mapped_column(String(20), nullable=True)
    fornecedor_nome: Mapped[str | None] = mapped_column(String(200), nullable=True)
    valor_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    documento_id: Mapped[int | None] = mapped_column(ForeignKey("entrada_documentos.id_documento", ondelete="SET NULL"), nullable=True)
    criado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)


class BuscaVisualReferencia(db.Model):
    """Foto tirada no app e confirmada pela pessoa como sendo deste item ("Será que temos!?", 26/11/2026).

    Cada confirmação vira mais uma foto de referência do item para a busca visual (busca_visual/servico.py), que
    assim aprende como o item aparece no almoxarifado, e não só na foto de catálogo. arquivo é relativo à pasta
    instance/busca_visual. codigo_item sem chave estrangeira, como em NFItemVinculo: item apagado só é ignorado.
    """
    __tablename__ = "busca_visual_referencias"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    arquivo: Mapped[str] = mapped_column(String(255), nullable=False)
    criado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)


class NFItemVinculo(db.Model):
    """Produto do fornecedor (CNPJ + código na NF) ligado a um item do GALINT na conferência (24/11/2026).

    Na próxima NF do mesmo fornecedor, a linha com esse código já vem ligada ao item. codigo_item fica
    sem chave estrangeira de propósito: apagar um item não pode travar por causa desta memória (o
    vínculo de item apagado é ignorado), e a troca de código de item atualiza esta coluna junto.
    """
    __tablename__ = "nf_item_vinculos"
    __table_args__ = (UniqueConstraint("cnpj_fornecedor", "codigo_fornecedor", name="uq_nf_item_vinculos_fornecedor_codigo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cnpj_fornecedor: Mapped[str] = mapped_column(String(14), nullable=False, index=True)
    codigo_fornecedor: Mapped[str] = mapped_column(String(60), nullable=False)
    descricao_fornecedor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    codigo_item: Mapped[str] = mapped_column(String(100), nullable=False)
    atualizado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)


class ItemGrupo(db.Model):
    """Produto genérico: itens iguais de marcas, códigos, embalagens ou NFs diferentes (24/11/2026).

    Pedido do usuário: "juntar produtos iguais como se fosse 1 para as retiradas" (ex.: JOELHO 25MM da
    Amanco e da Krona). Cada item continua com seu código, marca, NF e custo; o grupo soma o saldo e, na
    retirada, sai primeiro o mais antigo. Todos os membros têm a mesma unidade base.
    """
    __tablename__ = "item_grupos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nome: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    unidade: Mapped[str] = mapped_column(String(50), nullable=False)
    criado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    membros: Mapped[list["ItemGrupoMembro"]] = relationship("ItemGrupoMembro", back_populates="grupo", cascade="all, delete-orphan")


class ItemGrupoMembro(db.Model):
    """Item dentro de um grupo. Um item fica em no máximo um grupo.

    codigo_item sem chave estrangeira de propósito (como em nf_item_vinculos): apagar o item não trava,
    e a troca de código de item atualiza esta coluna junto.
    """
    __tablename__ = "item_grupo_membros"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    grupo_id: Mapped[int] = mapped_column(ForeignKey("item_grupos.id", ondelete="CASCADE"), nullable=False, index=True)
    codigo_item: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    grupo: Mapped["ItemGrupo"] = relationship("ItemGrupo", back_populates="membros")


class EntradaFiscalHistorico(db.Model):
    """Registro append-only de cada linha fiscal recebida ou removida."""
    __tablename__ = "entradas_fiscais_historico"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evento: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    ocorrido_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    documento_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    documento_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    codigo_item: Mapped[str] = mapped_column(String, nullable=False, index=True)
    descricao_item: Mapped[str | None] = mapped_column(Text, nullable=True)
    marca_item: Mapped[str | None] = mapped_column(String(200), nullable=True)
    categoria_item: Mapped[str | None] = mapped_column(String(120), nullable=True)
    tipo_documento: Mapped[str] = mapped_column(String(40), nullable=False)
    numero_documento: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    chave_acesso: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    data_emissao: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_recebimento: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    quantidade: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    unidade_quantidade: Mapped[str | None] = mapped_column(String(30), nullable=True)
    quantidade_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_unitario: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_unitario_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    unidade_preco: Mapped[str | None] = mapped_column(String(30), nullable=True)
    valor_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    lote: Mapped[str | None] = mapped_column(String(50), nullable=True)
    data_validade: Mapped[date | None] = mapped_column(Date, nullable=True)
    status_processamento: Mapped[str | None] = mapped_column(String(30), nullable=True)
    motivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    usuario_matricula: Mapped[str | None] = mapped_column(String(100), nullable=True)


class InventarioEvento(db.Model):
    __tablename__ = "inventario_eventos"

    id_evento: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str | None] = mapped_column(String, nullable=True)
    matricula: Mapped[str | None] = mapped_column(String, nullable=True)
    tipo: Mapped[str] = mapped_column(String, nullable=False)
    quantidade: Mapped[float] = mapped_column(Float, nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_evento: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)


class OperationLog(db.Model):
    __tablename__ = "operation_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    operation_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("itens.codigo_item", ondelete="SET NULL"), nullable=True, index=True)
    quantity_input: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantity_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_input: Mapped[str | None] = mapped_column(String(30), nullable=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True, index=True)
    source: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="success", index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)

    item: Mapped[Item | None] = relationship("Item")
    user: Mapped[Usuario | None] = relationship("Usuario")


class LedgerMovementType(TypeDecorator):
    impl = String(30)
    cache_ok = True

    _APP_TO_DB = {
        "entrada": "entrada",
        "in": "entrada",
        "saida": "saida",
        "out": "saida",
        "devolucao": "devolucao",
        "return": "devolucao",
        "retorno": "devolucao",
        "ajuste": "ajuste",
        "adjust": "ajuste",
        "inicial": "inicial",
        "initial": "inicial",
    }
    _DB_TO_APP = {
        "IN": "entrada",
        "ENTRADA": "entrada",
        "OUT": "saida",
        "SAIDA": "saida",
        "RETURN": "devolucao",
        "DEVOLUCAO": "devolucao",
        "RETORNO": "devolucao",
        "ADJUST": "ajuste",
        "AJUSTE": "ajuste",
        "INITIAL": "inicial",
        "INICIAL": "inicial",
    }

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        normalized = str(value).strip()
        if not normalized:
            return normalized
        return self._APP_TO_DB.get(normalized.lower(), normalized)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        normalized = str(value).strip().upper()
        return self._DB_TO_APP.get(normalized, str(value).strip())


class StockMovement(db.Model):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item", ondelete="CASCADE"), nullable=False, index=True)
    movement_type: Mapped[str] = mapped_column(LedgerMovementType(), nullable=False, index=True)
    quantity_base: Mapped[float] = mapped_column(Float, nullable=False)
    unit_base: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reference_type: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    reference_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)

    item: Mapped[Item] = relationship("Item", back_populates="stock_movements")


class WithdrawalIntention(db.Model):
    __tablename__ = "withdrawal_intentions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_matricula: Mapped[str | None] = mapped_column(
        ForeignKey("usuarios.matricula", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    search_query: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    requested_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    top_item_code: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    top_item_description: Mapped[str | None] = mapped_column(String(240), nullable=True)
    top_item_photo_path: Mapped[str | None] = mapped_column(String(240), nullable=True)
    top_item_stock_text: Mapped[str | None] = mapped_column(String(80), nullable=True)
    top_item_stock_status: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    is_compatible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)

    user: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[user_matricula])


class StockBalance(db.Model):
    __tablename__ = "stock_balances"

    product_id: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item", ondelete="CASCADE"), primary_key=True)
    quantity_base: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    read_model_ready: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    item: Mapped[Item] = relationship("Item", back_populates="stock_balance")


class ConferenciaSaldo(db.Model):
    """Contagem física registrada (08/12/2026), mesmo quando o saldo já estava certo.

    Marca do "Saldo a conferir" (services/saldo_a_conferir.py): a contagem que confirma o saldo não grava ajuste, e o
    item ficaria na lista para sempre. Nada aqui entra na conta do estoque.
    """

    __tablename__ = "conferencias_saldo"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    saldo_base: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    alterou: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    matricula: Mapped[str | None] = mapped_column(String(40), nullable=True)
    origem: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)


# Bancos onde a coluna read_model_ready já foi vista. Ler a estrutura da tabela custa várias
# consultas ao catálogo e esta checagem roda até 3 vezes por item ao calcular saldo: na lista do
# app (1.043 itens) eram ~12 mil consultas só disso. A coluna não some depois de criada, então
# só o "sim" fica guardado; o "não" (banco ainda sem a migração) continua sendo conferido.
_STOCK_BALANCE_READ_MODEL_READY_ENGINES: set[tuple[int, str]] = set()


def stock_balance_supports_read_model_ready() -> bool:
    try:
        bind = db.session.get_bind()
        engine = getattr(bind, "engine", bind)
        cache_key = (id(engine), str(getattr(engine, "url", "")))
    except Exception:
        return False
    if cache_key in _STOCK_BALANCE_READ_MODEL_READY_ENGINES:
        return True
    try:
        column_names = {
            str(column.get("name"))
            for column in sa_inspect(bind).get_columns("stock_balances")
        }
    except Exception:
        return False
    supported = "read_model_ready" in column_names
    if supported:
        _STOCK_BALANCE_READ_MODEL_READY_ENGINES.add(cache_key)
    return supported


class ProductDimension(db.Model):
    __tablename__ = "product_dimensions"
    __table_args__ = (
        UniqueConstraint("product_id", "dimension", name="uq_product_dimensions_product_dimension"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item", ondelete="CASCADE"), nullable=False, index=True)
    dimension: Mapped[str] = mapped_column(String(30), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    item: Mapped[Item] = relationship("Item", back_populates="product_dimensions")


class ProductUnit(db.Model):
    __tablename__ = "product_units"
    __table_args__ = (
        UniqueConstraint("product_id", "unit_code", name="uq_product_units_product_unit_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item", ondelete="CASCADE"), nullable=False, index=True)
    unit_code: Mapped[str] = mapped_column(String(30), nullable=False)
    unit_label: Mapped[str] = mapped_column(String(80), nullable=False)
    dimension: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_base: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    item: Mapped[Item] = relationship("Item", back_populates="product_units")


class ProductUnitConversion(db.Model):
    __tablename__ = "product_unit_conversions"
    __table_args__ = (
        UniqueConstraint(
            "product_id",
            "from_unit",
            "to_unit",
            name="uq_product_unit_conversions_product_from_to",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item", ondelete="CASCADE"), nullable=False, index=True)
    from_unit: Mapped[str] = mapped_column(String(30), nullable=False)
    to_unit: Mapped[str] = mapped_column(String(30), nullable=False)
    factor: Mapped[float] = mapped_column(Float, nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    item: Mapped[Item] = relationship("Item", back_populates="product_unit_conversions")


class ChatMessage(db.Model):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    matricula: Mapped[str | None] = mapped_column(String, nullable=True)
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    data_envio: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)


class MaterialInventario(db.Model):
    __tablename__ = "material_inventario"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    saida_id: Mapped[int | None] = mapped_column(ForeignKey("saidas.id_saida"), nullable=True)
    codigo_item: Mapped[str | None] = mapped_column(String, nullable=True)
    matricula: Mapped[str | None] = mapped_column(String, nullable=True)
    responsavel_nome: Mapped[str | None] = mapped_column(String, nullable=True)
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_registro: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    saida: Mapped[Saida | None] = relationship("Saida", backref="material_inventario")


class DescarteAutorizacao(db.Model):
    __tablename__ = "descarte_autorizacoes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gerente_nome: Mapped[str] = mapped_column(String, nullable=False)
    comentario: Mapped[str | None] = mapped_column(Text, nullable=True)
    conteudo: Mapped[str | None] = mapped_column(Text, nullable=True)
    arquivo_relatorio: Mapped[str] = mapped_column(String, nullable=False)
    data_autorizacao: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)


class TelegramConfig(db.Model):
    __tablename__ = "telegram_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_token: Mapped[str | None] = mapped_column(String, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_on_withdrawal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    alert_weekday_time: Mapped[str | None] = mapped_column(String, nullable=True, default="16:20")
    alert_saturday_time: Mapped[str | None] = mapped_column(String, nullable=True, default="11:00")
    alert_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_updated: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)
    # Low stock notifications
    low_stock_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    low_stock_weekly_count: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    low_stock_daily_count: Mapped[int] = mapped_column(Integer, nullable=False, default=3)


class LoginTentativa(db.Model):
    """Senhas erradas por pessoa e por endereço (01/12/2026, services/login_tentativas.py): 5 erros em 15 minutos
    bloqueiam por 15 minutos. Preparação para o GALINT na internet (galint-almoxarifado.com.br), como o Pipocas."""

    __tablename__ = "login_tentativas"

    chave: Mapped[str] = mapped_column(String(200), primary_key=True)  # "pessoa:<matrícula>" ou "ip:<endereço>"
    falhas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    primeira_falha: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    bloqueado_ate: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class QrLogin(db.Model):
    """Entrar no GALINT pelo navegador com o app (01/12/2026, services/login_qr.py). Pedido do usuário: "quero que o
    GALINT faça login via web igual ao Pipocas, por QR Code". A tela de login mostra o QR (o código vai para o banco só
    como hash) e um número; o app lê o QR, a pessoa toca no mesmo número e confirma com a digital; o navegador que pediu
    (o segredo fica na sessão dele) entra. Vale 2 minutos e uma vez.
    status: aguardando → lido (o app leu) → aprovado (número certo e digital) → usado; ou recusado / vencido."""

    __tablename__ = "qr_login"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    segredo_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    numero: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="aguardando")
    lido_por: Mapped[str | None] = mapped_column(String(64), nullable=True)   # matrícula de quem leu no app
    matricula: Mapped[str | None] = mapped_column(String(64), nullable=True)  # quem entra (aprovado)
    navegador: Mapped[str | None] = mapped_column(String(160), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TelegramUser(db.Model):
    __tablename__ = "telegram_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    matricula: Mapped[str] = mapped_column(ForeignKey("usuarios.matricula"), nullable=False, unique=True)
    chat_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    celular: Mapped[str | None] = mapped_column(String, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    can_withdraw_via_telegram: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        comment="Permite que o usuário faça retiradas via Telegram (escaneando código de barras)"
    )
    can_create_item_via_telegram: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        comment="Permite que o usuário cadastre itens via Telegram"
    )
    can_update_item_via_telegram: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        comment="Permite que o usuário edite itens existentes via Telegram"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    last_notification: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    usuario: Mapped[Usuario] = relationship("Usuario", backref=backref("telegram_config", cascade="all, delete-orphan"))


class TelegramNotificationPreferences(db.Model):
    """Preferências de notificações do Telegram por usuário.
    
    Permite que cada usuário escolha quais tipos de notificações deseja receber
    por categoria de material/ferramenta e tipo de operação (retirada/devolução).
    
    Categorias suportadas:
    - Ferramentas
    - Limpeza
    - Elétrico
    - Hidráulico
    - Construção
    - Pintura/Drywall
    - Piscina
    - EPIs (Equipamentos de Proteção Individual)
    """
    __tablename__ = "telegram_notification_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_user_id: Mapped[int] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), 
        nullable=False, 
        unique=True
    )
    
    # Ferramentas
    notify_ferramenta_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de ferramentas"
    )
    notify_ferramenta_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de ferramentas"
    )
    
    # Limpeza
    notify_limpeza_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de materiais de limpeza"
    )
    notify_limpeza_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de materiais de limpeza"
    )
    
    # Elétrico
    notify_eletrico_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de materiais elétricos"
    )
    notify_eletrico_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de materiais elétricos"
    )
    
    # Hidráulico
    notify_hidraulico_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de materiais hidráulicos"
    )
    notify_hidraulico_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de materiais hidráulicos"
    )
    
    # Construção
    notify_construcao_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de materiais de construção"
    )
    notify_construcao_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de materiais de construção"
    )
    
    # Pintura/Drywall
    notify_pintura_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de materiais de pintura/drywall"
    )
    notify_pintura_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de materiais de pintura/drywall"
    )
    
    # Piscina
    notify_piscina_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de materiais de piscina"
    )
    notify_piscina_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de materiais de piscina"
    )
    
    # EPIs
    notify_epi_withdrawal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de retirada de EPIs"
    )
    notify_epi_return: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True,
        comment="Receber notificações de devolução de EPIs"
    )
    
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db
    )

    # Relacionamento
    telegram_user: Mapped[TelegramUser] = relationship(
        "TelegramUser", 
        backref=backref("notification_preferences", uselist=False, cascade="all, delete-orphan")
    )
    
    @staticmethod
    def normalize_category(categoria: str) -> str:
        """Normaliza nome da categoria para o padrão do sistema.
        
        Args:
            categoria: Nome da categoria do item (ex: "Material Elétrico", "Ferramenta")
            
        Returns:
            Nome normalizado (ex: "eletrico", "ferramenta")
        """
        if not categoria:
            return "outros"
            
        categoria_lower = categoria.lower().strip()
        
        # Mapeamento de variações para nomes padronizados
        mappings = {
            "ferramenta": ["ferramenta", "ferramentas", "tool", "tools"],
            "limpeza": ["limpeza", "material de limpeza", "materiais de limpeza"],
            "eletrico": ["elétrico", "eletrico", "material elétrico", "material eletrico", "materiais elétricos"],
            "hidraulico": ["hidráulico", "hidraulico", "material hidráulico", "material hidraulico", "materiais hidráulicos"],
            "construcao": ["construção", "construcao", "material de construção", "material de construcao", "construcao civil"],
            "pintura": ["pintura", "drywall", "pintura/drywall", "material de pintura", "gesso"],
            "piscina": ["piscina", "material de piscina", "materiais de piscina"],
            "epi": ["epi", "epis", "equipamento de proteção", "equipamento de protecao", "segurança"],
        }
        
        for normalized, variations in mappings.items():
            if any(var in categoria_lower for var in variations):
                return normalized
                
        return "outros"
    
    def should_notify(self, categoria: str, is_return: bool = False) -> bool:
        """Verifica se o usuário deve receber notificação para uma categoria e tipo de operação.
        
        Args:
            categoria: Categoria do item (ex: "Material Elétrico", "Ferramenta")
            is_return: True se for devolução, False se for retirada
            
        Returns:
            True se deve notificar, False caso contrário
        """
        normalized = self.normalize_category(categoria)
        operation = "return" if is_return else "withdrawal"
        field_name = f"notify_{normalized}_{operation}"
        
        # Se a categoria não foi mapeada, notifica por padrão
        if not hasattr(self, field_name):
            return True
            
        return getattr(self, field_name, True)


class TelegramConversation(db.Model):
    """Armazena estado de conversas ativas para registro automático."""
    __tablename__ = "telegram_conversations"

    chat_id: Mapped[str] = mapped_column(String, primary_key=True)
    state: Mapped[str] = mapped_column(String, nullable=False)  # 'awaiting_name', 'awaiting_cargo', 'completed'
    nome_informado: Mapped[str | None] = mapped_column(String, nullable=True)
    cargo_informado: Mapped[str | None] = mapped_column(String, nullable=True)
    celular_informado: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)


class TelegramNotification(db.Model):
    __tablename__ = "telegram_notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[str] = mapped_column(String, nullable=False)
    recipient_name: Mapped[str | None] = mapped_column(String, nullable=True)
    message_type: Mapped[str] = mapped_column(String, nullable=False)  # 'withdrawal', 'alert', 'test'
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)  # 'sent', 'failed'
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    saida_id: Mapped[int | None] = mapped_column(ForeignKey("saidas.id_saida"), nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    saida: Mapped[Saida | None] = relationship("Saida", backref="telegram_notifications")


class TelegramOutbox(db.Model):
    """Fila persistente (outbox) para envio confiável via Telegram.

    Objetivo:
    - Registrar a intenção de envio antes de chamar a API.
    - Permitir retry/backoff automático e resiliência a restart.
    - Garantir idempotência via `idempotency_key`.

    Observação:
    - Mantemos `TelegramNotification` como histórico/visibilidade. O outbox aponta
      para uma notificação única (`notification_id`) que é atualizada a cada tentativa.
    """

    __tablename__ = "telegram_outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)

    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")  # pending/failed/sent/dead
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    available_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0 = ilimitado
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    chat_id: Mapped[str] = mapped_column(String, nullable=False)
    recipient_name: Mapped[str | None] = mapped_column(String, nullable=True)
    message_type: Mapped[str] = mapped_column(String, nullable=False)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    parse_mode: Mapped[str | None] = mapped_column(String, nullable=True, default="HTML")
    reply_markup_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Referências opcionais (para rastreabilidade/idempotência por evento)
    saida_id: Mapped[int | None] = mapped_column(ForeignKey("saidas.id_saida"), nullable=True)
    entrada_id: Mapped[int | None] = mapped_column(ForeignKey("entradas.id_entrada"), nullable=True)
    inventario_evento_id: Mapped[int | None] = mapped_column(
        ForeignKey("inventario_eventos.id_evento"), nullable=True
    )

    notification_id: Mapped[int | None] = mapped_column(
        ForeignKey("telegram_notifications.id"), nullable=True
    )

    notification: Mapped[TelegramNotification | None] = relationship(
        "TelegramNotification", backref="outbox_message", uselist=False
    )


class NotificationRouterConfig(db.Model):
    __tablename__ = "notification_router_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    default_channel: Mapped[str] = mapped_column(String(20), nullable=False, default="telegram")
    telegram_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    push_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="expo")
    push_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    circuit_fail_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    circuit_timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    circuit_cooldown_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    telegram_fail_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    telegram_last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    telegram_last_failure_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    telegram_last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    telegram_unhealthy_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)


class GalintNotifyMessage(db.Model):
    __tablename__ = "galint_notify_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="general")
    message_type: Mapped[str] = mapped_column(String(80), nullable=False, default="info")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)


class GalintNotifyRecipient(db.Model):
    __tablename__ = "galint_notify_recipients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("galint_notify_messages.id", ondelete="CASCADE"), nullable=False)
    matricula: Mapped[str] = mapped_column(ForeignKey("usuarios.matricula", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unread")
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    __table_args__ = (
        UniqueConstraint("message_id", "matricula", name="uq_notify_message_recipient"),
    )

    message: Mapped[GalintNotifyMessage] = relationship(
        "GalintNotifyMessage",
        backref=backref("recipients", cascade="all, delete-orphan"),
    )
    usuario: Mapped[Usuario] = relationship("Usuario", backref="notify_recipients")


class DevicePushToken(db.Model):
    __tablename__ = "device_push_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    matricula: Mapped[str] = mapped_column(ForeignKey("usuarios.matricula", ondelete="CASCADE"), nullable=False)
    device_uuid: Mapped[str] = mapped_column(String(120), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="expo")
    token: Mapped[str] = mapped_column(Text, nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_push_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    __table_args__ = (
        UniqueConstraint("device_uuid", "provider", name="uq_device_push_provider"),
    )

    usuario: Mapped[Usuario] = relationship("Usuario", backref="push_tokens")


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self) -> None:
        self.deleted_at = TimeService.now_db()

    @classmethod
    def active_query(cls):
        return cls.query.filter(cls.deleted_at.is_(None))


class Device(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_uuid: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False, unique=True)

    platform: Mapped[str] = mapped_column(String(20), nullable=False, default="android")
    manufacturer: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    os_version: Mapped[str | None] = mapped_column(String(50), nullable=True)

    apk_version: Mapped[str] = mapped_column(String(20), nullable=False)
    apk_build_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    apk_channel: Mapped[str] = mapped_column(String(20), nullable=False)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")

    current_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True
    )

    first_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)

    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    blocked_by: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    current_user: Mapped[Usuario | None] = relationship(
        "Usuario", foreign_keys=[current_user_id], backref="devices"
    )
    blocked_by_user: Mapped[Usuario | None] = relationship(
        "Usuario", foreign_keys=[blocked_by], backref="blocked_devices"
    )
    sessions: Mapped[list[DeviceSession]] = relationship(
        "DeviceSession", back_populates="device", cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list[ApkAuditLog]] = relationship("ApkAuditLog", back_populates="device")

    @property
    def is_online(self) -> bool:
        if not self.last_heartbeat_at:
            return False
        cutoff = TimeService.now_db() - timedelta(minutes=5)
        return self.last_heartbeat_at >= cutoff

    def block(self, reason: str, admin_id: str | None) -> None:
        self.status = "blocked"
        self.blocked_at = TimeService.now_db()
        self.blocked_reason = reason
        self.blocked_by = admin_id
        DeviceSession.query.filter_by(device_id=self.id, status="active").update(
            {"status": "revoked", "revoked_at": TimeService.now_db()}
        )
        ApkAuditLog.log_action(
            action_type="block_device",
            device_id=self.id,
            admin_id=admin_id,
            details={"reason": reason},
        )

    def force_logout(self, admin_id: str | None) -> None:
        sessions = DeviceSession.query.filter_by(device_id=self.id, status="active").all()
        for session in sessions:
            session.revoke(reason="Admin force logout", admin_id=admin_id)


class DeviceSession(db.Model, TimestampMixin):
    __tablename__ = "device_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("usuarios.matricula", ondelete="CASCADE"), nullable=False)

    session_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    refresh_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    logged_in_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    logged_out_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")

    revoked_by: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    device: Mapped[Device] = relationship("Device", back_populates="sessions")
    user: Mapped[Usuario] = relationship("Usuario", foreign_keys=[user_id], backref="device_sessions")
    revoked_by_user: Mapped[Usuario | None] = relationship("Usuario", foreign_keys=[revoked_by])
    audit_logs: Mapped[list[ApkAuditLog]] = relationship("ApkAuditLog", back_populates="session")

    __table_args__ = (
        CheckConstraint(
            "logged_out_at IS NULL OR logged_out_at >= logged_in_at",
            name="chk_logout_after_login",
        ),
        CheckConstraint(
            "expires_at >= logged_in_at",
            name="chk_expires_after_login",
        ),
    )

    def revoke(self, reason: str, admin_id: str | None = None) -> None:
        self.status = "revoked"
        self.revoked_at = TimeService.now_db()
        self.revoke_reason = reason
        self.revoked_by = admin_id
        ApkAuditLog.log_action(
            action_type="revoke_session",
            device_id=self.device_id,
            user_id=self.user_id,
            admin_id=admin_id,
            details={"reason": reason, "session_id": self.id},
        )

    @classmethod
    def validate_token(cls, token_hash: str):
        return (
            cls.query.filter(
                cls.session_token_hash == token_hash,
                cls.status == "active",
                cls.expires_at > TimeService.now_db(),
            )
            .first()
        )


class ApkVersion(db.Model, TimestampMixin):
    __tablename__ = "apk_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_name: Mapped[str] = mapped_column(String(20), nullable=False)
    version_code: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)

    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    release_date: Mapped[date] = mapped_column(Date, nullable=False, default=func.current_date())
    release_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    download_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    eas_build_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    eas_update_group_id: Mapped[str | None] = mapped_column(String(100), nullable=True)

    created_by: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_by_user: Mapped[Usuario | None] = relationship("Usuario", foreign_keys=[created_by])

    __table_args__ = (
        CheckConstraint("version_code > 0", name="chk_version_positive"),
        UniqueConstraint("version_name", "channel", name="uq_version_channel"),
    )

    @classmethod
    def get_latest_mandatory(cls, channel: str = "production"):
        return (
            cls.query.filter_by(channel=channel, is_mandatory=True)
            .order_by(cls.version_code.desc())
            .first()
        )

    @classmethod
    def is_version_allowed(cls, version_name: str, channel: str) -> bool:
        version = cls.query.filter_by(version_name=version_name, channel=channel).first()
        if not version:
            return True
        return not version.is_blocked


class FeatureFlag(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "feature_flags"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    flag_key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    flag_type: Mapped[str] = mapped_column(String(50), nullable=False, default="boolean")
    default_value: Mapped[str | None] = mapped_column(Text, nullable=True)

    requires_app_restart: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    min_app_version: Mapped[str | None] = mapped_column(String(20), nullable=True)

    created_by: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_by_user: Mapped[Usuario | None] = relationship("Usuario", foreign_keys=[created_by])

    assignments: Mapped[list[FeatureAssignment]] = relationship(
        "FeatureAssignment", back_populates="feature_flag", cascade="all, delete-orphan"
    )


class FeatureAssignment(db.Model, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "feature_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    feature_flag_id: Mapped[int] = mapped_column(
        ForeignKey("feature_flags.id", ondelete="CASCADE"), nullable=False
    )

    target_type: Mapped[str] = mapped_column(
        Enum("user", "device", "profile", name="target_type_enum"), nullable=False
    )
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)

    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    override_value: Mapped[str | None] = mapped_column(Text, nullable=True)

    assigned_by: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    feature_flag: Mapped[FeatureFlag] = relationship("FeatureFlag", back_populates="assignments")
    assigned_by_user: Mapped[Usuario | None] = relationship("Usuario", foreign_keys=[assigned_by])

    __table_args__ = (
        UniqueConstraint("feature_flag_id", "target_type", "target_id", name="uq_feature_assignment"),
    )


class ApkAuditLog(db.Model):
    __tablename__ = "apk_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    user_id: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    admin_id: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)

    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    action_result: Mapped[str] = mapped_column(String(20), nullable=False, default="success")

    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    apk_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("device_sessions.id", ondelete="SET NULL"), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    user: Mapped[Usuario | None] = relationship("Usuario", foreign_keys=[user_id])
    admin: Mapped[Usuario | None] = relationship("Usuario", foreign_keys=[admin_id])
    device: Mapped[Device | None] = relationship("Device", back_populates="audit_logs")
    session: Mapped[DeviceSession | None] = relationship("DeviceSession", back_populates="audit_logs")

    @classmethod
    def log_action(cls, action_type: str, action_result: str = "success", **kwargs):
        log = cls(
            action_type=action_type,
            action_result=action_result,
            user_id=kwargs.get("user_id"),
            device_id=kwargs.get("device_id"),
            admin_id=kwargs.get("admin_id"),
            ip_address=kwargs.get("ip_address"),
            apk_version=kwargs.get("apk_version"),
            session_id=kwargs.get("session_id"),
            details=kwargs.get("details"),
        )
        db.session.add(log)
        db.session.commit()
        return log

    @classmethod
    def get_device_history(cls, device_id: int, limit: int = 50):
        return (
            cls.query.filter_by(device_id=device_id)
            .order_by(cls.occurred_at.desc())
            .limit(limit)
            .all()
        )

class RetiradaFerramenta(db.Model):
    """Controle de retirada temporária de ferramentas com devolução obrigatória."""
    
    __tablename__ = "retiradas_ferramentas"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item"), nullable=False)
    matricula: Mapped[str] = mapped_column(ForeignKey("usuarios.matricula"), nullable=False)
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    local_servico: Mapped[str | None] = mapped_column(Text, nullable=True)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    data_retirada: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    data_devolucao: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    data_prevista_devolucao: Mapped[date | None] = mapped_column(Date, nullable=True)
    
    status: Mapped[str] = mapped_column(
        String(20), 
        nullable=False, 
        default='em_uso'
    )  # em_uso, devolvida, atrasada, para_reparo
    
    observacao_devolucao: Mapped[str | None] = mapped_column(Text, nullable=True)
    observacao_reparo: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)
    
    # Relationships
    item: Mapped[Item] = relationship("Item")
    usuario: Mapped[Usuario] = relationship("Usuario")
    
    __table_args__ = (
        CheckConstraint("status IN ('em_uso', 'devolvida', 'atrasada', 'para_reparo')", name="check_status"),
        CheckConstraint("quantidade > 0", name="check_quantidade_positiva"),
    )
    
    def __init__(self, codigo_item: str, matricula: str, quantidade: int, local_servico: str | None = None, 
                 observacao: str | None = None, data_prevista_devolucao: date | None = None, status: str = 'em_uso'):
        self.codigo_item = codigo_item
        self.matricula = matricula
        self.quantidade = quantidade
        self.local_servico = local_servico
        self.observacao = observacao
        self.data_prevista_devolucao = data_prevista_devolucao
        self.status = status
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "codigo_item": self.codigo_item,
            "descricao": self.item.descricao if self.item else "",
            "matricula": self.matricula,
            "matricula_ultimos5": self.matricula[-5:] if self.matricula and len(self.matricula) >= 5 else self.matricula,
            "nome_usuario": self.usuario.nome if self.usuario else "",
            "quantidade": self.quantidade,
            "local_servico": self.local_servico,
            "observacao": self.observacao,
            "data_retirada": self.data_retirada,
            "data_devolucao": self.data_devolucao,
            "data_prevista_devolucao": self.data_prevista_devolucao,
            "status": self.status,
            "observacao_devolucao": self.observacao_devolucao,
            "observacao_reparo": self.observacao_reparo,
            "dias_em_uso": (TimeService.now_db() - self.data_retirada).days if not self.data_devolucao else 0,
            "esta_atrasada": self.verificar_atraso(),
        }
    
    def verificar_atraso(self) -> bool:
        """Verifica se a ferramenta está atrasada (passou de um dia e não foi devolvida)."""
        if self.status == 'devolvida':
            return False
        if self.data_prevista_devolucao:
            return date.today() > self.data_prevista_devolucao
        # Se não tem data prevista, considera atrasada se passou de 1 dia
        return (TimeService.now_db() - self.data_retirada).days > 0
    
    def registrar_devolucao(self, observacao: str | None = None):
        """Registra a devolução da ferramenta."""
        self.data_devolucao = TimeService.now_db()
        self.status = 'devolvida'
        if observacao:
            self.observacao_devolucao = observacao
    
    def marcar_para_reparo(self, observacao: str):
        """Marca a ferramenta para reparo."""
        self.status = 'para_reparo'
        self.observacao_reparo = observacao
        if not self.data_devolucao:
            self.data_devolucao = TimeService.now_db()


class EntradaRegistro30Dias(db.Model):
    """Controla ciclos de 30 dias de registro de entradas e PDFs gerados."""
    __tablename__ = "entradas_registro_30_dias"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    data_inicio: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    data_fim: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    pdf_gerado: Mapped[bool] = mapped_column(Boolean, default=False)
    pdf_caminho: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_nome_arquivo: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_geracao_pdf: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    data_criacao: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)


class FerramentaEmUso(db.Model):
    """Registra ferramentas que estão em uso por colaboradores (controle patrimonial)."""
    __tablename__ = "ferramentas_em_uso"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item", ondelete="CASCADE"), nullable=False)
    codigo_patrimonial: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    matricula: Mapped[str] = mapped_column(ForeignKey("usuarios.matricula", ondelete="CASCADE"), nullable=False)
    data_retirada: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    data_devolucao: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    saida_id: Mapped[int | None] = mapped_column(ForeignKey("saidas.id_saida", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default='EM_USO', index=True)
    
    # Relationships
    item: Mapped[Item | None] = relationship("Item", foreign_keys=[codigo_item])
    usuario: Mapped[Usuario | None] = relationship("Usuario", foreign_keys=[matricula])
    saida: Mapped[Saida | None] = relationship("Saida", foreign_keys=[saida_id])
    
    def to_dict(self) -> dict[str, object]:
        """Converte para dicionário."""
        return {
            "id": self.id,
            "codigo_item": self.codigo_item,
            "codigo_patrimonial": self.codigo_patrimonial,
            "matricula": self.matricula,
            "usuario_nome": self.usuario.nome if self.usuario else None,
            "item_descricao": self.item.descricao if self.item else None,
            "data_retirada": self.data_retirada.isoformat() if self.data_retirada else None,
            "data_devolucao": self.data_devolucao.isoformat() if self.data_devolucao else None,
            "observacao": self.observacao,
            "saida_id": self.saida_id,
            "status": self.status,
        }


class EmpresaConfig(db.Model):
    """Configurações da empresa (multi-tenant)."""
    __tablename__ = "empresa_config"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    
    # Dados da Empresa
    nome_empresa: Mapped[str] = mapped_column(String(200), nullable=False)
    nome_fantasia: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cnpj: Mapped[str | None] = mapped_column(String(18), nullable=True)
    
    # Endereço
    endereco_rua: Mapped[str | None] = mapped_column(String(255), nullable=True)
    endereco_numero: Mapped[str | None] = mapped_column(String(20), nullable=True)
    endereco_complemento: Mapped[str | None] = mapped_column(String(100), nullable=True)
    endereco_bairro: Mapped[str | None] = mapped_column(String(100), nullable=True)
    endereco_cidade: Mapped[str | None] = mapped_column(String(100), nullable=True)
    endereco_estado: Mapped[str | None] = mapped_column(String(2), nullable=True)
    endereco_cep: Mapped[str | None] = mapped_column(String(10), nullable=True)
    
    # Contato
    telefone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    telefone_secundario: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    site: Mapped[str | None] = mapped_column(String(100), nullable=True)
    
    # Logo
    logo_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    logo_width: Mapped[int] = mapped_column(Integer, default=150)
    logo_height: Mapped[int] = mapped_column(Integer, default=80)

    # Aparência (Configurações → Aparência): menu, destaque e fundo em #rrggbb. Vazio = cores
    # originais do GALINT. O app lê as mesmas cores em /api/mobile/tema.
    tema_menu: Mapped[str | None] = mapped_column(String(7), nullable=True)
    tema_destaque: Mapped[str | None] = mapped_column(String(7), nullable=True)
    tema_fundo: Mapped[str | None] = mapped_column(String(7), nullable=True)

    # Sistema
    primeira_execucao: Mapped[bool] = mapped_column(Boolean, default=True)
    setup_completo: Mapped[bool] = mapped_column(Boolean, default=False)
    versao_instalada: Mapped[str | None] = mapped_column(String(20), nullable=True)
    
    # Metadados
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=TimeService.now_db)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, default=TimeService.now_db, onupdate=TimeService.now_db)
    
    def to_dict(self) -> dict[str, object]:
        """Converte para dicionário."""
        return {
            "id": self.id,
            "nome_empresa": self.nome_empresa,
            "nome_fantasia": self.nome_fantasia,
            "cnpj": self.cnpj,
            "endereco_completo": self.get_endereco_completo(),
            "telefone": self.telefone,
            "telefone_secundario": self.telefone_secundario,
            "email": self.email,
            "site": self.site,
            "logo_path": self.logo_path,
            "logo_width": self.logo_width,
            "logo_height": self.logo_height,
            "primeira_execucao": self.primeira_execucao,
            "setup_completo": self.setup_completo,
            "versao_instalada": self.versao_instalada,
        }
    
    def get_endereco_completo(self) -> str:
        """Retorna endereço formatado."""
        partes = []
        
        if self.endereco_rua:
            rua = self.endereco_rua
            if self.endereco_numero:
                rua += f", {self.endereco_numero}"
            if self.endereco_complemento:
                rua += f" - {self.endereco_complemento}"
            partes.append(rua)
        
        if self.endereco_bairro:
            partes.append(self.endereco_bairro)
        
        if self.endereco_cidade and self.endereco_estado:
            partes.append(f"{self.endereco_cidade}/{self.endereco_estado}")
        
        if self.endereco_cep:
            partes.append(f"CEP: {self.endereco_cep}")
        
        return " - ".join(partes) if partes else ""


class RelatorioConfig(db.Model):
    """Configurações de relatórios e templates."""
    __tablename__ = "relatorio_config"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    
    # Cabeçalho
    cabecalho_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    cabecalho_altura_mm: Mapped[int] = mapped_column(Integer, default=40)
    cabecalho_mostrar_logo: Mapped[bool] = mapped_column(Boolean, default=True)
    cabecalho_cor_texto: Mapped[str] = mapped_column(String(7), default="#000000")
    cabecalho_fonte: Mapped[str] = mapped_column(String(50), default="Helvetica")
    cabecalho_tamanho_fonte: Mapped[int] = mapped_column(Integer, default=10)
    
    # Rodapé
    rodape_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    rodape_altura_mm: Mapped[int] = mapped_column(Integer, default=20)
    rodape_cor_texto: Mapped[str] = mapped_column(String(7), default="#666666")
    rodape_tamanho_fonte: Mapped[int] = mapped_column(Integer, default=8)
    rodape_mostrar_data: Mapped[bool] = mapped_column(Boolean, default=True)
    rodape_mostrar_pagina: Mapped[bool] = mapped_column(Boolean, default=True)
    
    # Estilo Geral
    cor_primaria: Mapped[str] = mapped_column(String(7), default="#007bff")
    cor_secundaria: Mapped[str] = mapped_column(String(7), default="#6c757d")
    cor_sucesso: Mapped[str] = mapped_column(String(7), default="#28a745")
    cor_perigo: Mapped[str] = mapped_column(String(7), default="#dc3545")
    cor_aviso: Mapped[str] = mapped_column(String(7), default="#ffc107")
    fonte_principal: Mapped[str] = mapped_column(String(50), default="Helvetica")
    fonte_tabelas: Mapped[str] = mapped_column(String(50), default="Courier")
    
    # Metadados
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=TimeService.now_db)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, default=TimeService.now_db, onupdate=TimeService.now_db)
    
    def to_dict(self) -> dict[str, object]:
        """Converte para dicionário."""
        return {
            "id": self.id,
            "cabecalho_template": self.cabecalho_template,
            "cabecalho_altura_mm": self.cabecalho_altura_mm,
            "cabecalho_mostrar_logo": self.cabecalho_mostrar_logo,
            "cabecalho_cor_texto": self.cabecalho_cor_texto,
            "cabecalho_fonte": self.cabecalho_fonte,
            "cabecalho_tamanho_fonte": self.cabecalho_tamanho_fonte,
            "rodape_template": self.rodape_template,
            "rodape_altura_mm": self.rodape_altura_mm,
            "rodape_cor_texto": self.rodape_cor_texto,
            "rodape_tamanho_fonte": self.rodape_tamanho_fonte,
            "rodape_mostrar_data": self.rodape_mostrar_data,
            "rodape_mostrar_pagina": self.rodape_mostrar_pagina,
            "cor_primaria": self.cor_primaria,
            "cor_secundaria": self.cor_secundaria,
            "fonte_principal": self.fonte_principal,
            "fonte_tabelas": self.fonte_tabelas,
        }


class FinanceConfig(db.Model):
    """Configurações financeiras para fechamento e prestação de contas."""
    __tablename__ = "finance_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dia_fechamento: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    mes_fechamento: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    destacar_sem_comprovacao: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    permitir_fechamento_manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    titulo_relatorio_anual: Mapped[str | None] = mapped_column(String(200), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "dia_fechamento": self.dia_fechamento,
            "mes_fechamento": self.mes_fechamento,
            "destacar_sem_comprovacao": self.destacar_sem_comprovacao,
            "permitir_fechamento_manual": self.permitir_fechamento_manual,
            "titulo_relatorio_anual": self.titulo_relatorio_anual,
        }


class FinanceSupplier(db.Model):
    """Cadastro mestre de fornecedores/lojas usados nos lançamentos financeiros."""
    __tablename__ = "finance_fornecedores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    razao_social: Mapped[str] = mapped_column(String(200), nullable=False)
    nome_fantasia: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cnpj: Mapped[str | None] = mapped_column(String(18), nullable=True, unique=True)
    inscricao_estadual: Mapped[str | None] = mapped_column(String(30), nullable=True)
    endereco_rua: Mapped[str | None] = mapped_column(String(255), nullable=True)
    endereco_numero: Mapped[str | None] = mapped_column(String(20), nullable=True)
    endereco_complemento: Mapped[str | None] = mapped_column(String(100), nullable=True)
    endereco_bairro: Mapped[str | None] = mapped_column(String(100), nullable=True)
    endereco_cidade: Mapped[str | None] = mapped_column(String(100), nullable=True)
    endereco_estado: Mapped[str | None] = mapped_column(String(2), nullable=True)
    endereco_cep: Mapped[str | None] = mapped_column(String(10), nullable=True)
    telefone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    site: Mapped[str | None] = mapped_column(String(120), nullable=True)
    situacao_cadastral: Mapped[str | None] = mapped_column(String(40), nullable=True)
    api_origem: Mapped[str | None] = mapped_column(String(40), nullable=True)
    data_consulta_cnpj: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    def nome_exibicao(self) -> str:
        return (self.nome_fantasia or self.razao_social or "Fornecedor sem nome").strip()

    def endereco_completo(self) -> str:
        partes: list[str] = []
        if self.endereco_rua:
            rua = self.endereco_rua
            if self.endereco_numero:
                rua += f", {self.endereco_numero}"
            if self.endereco_complemento:
                rua += f" - {self.endereco_complemento}"
            partes.append(rua)
        if self.endereco_bairro:
            partes.append(self.endereco_bairro)
        cidade_uf = " / ".join(p for p in [self.endereco_cidade, self.endereco_estado] if p)
        if cidade_uf:
            partes.append(cidade_uf)
        if self.endereco_cep:
            partes.append(f"CEP {self.endereco_cep}")
        return " - ".join(partes)

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "razao_social": self.razao_social,
            "nome_fantasia": self.nome_fantasia,
            "nome_exibicao": self.nome_exibicao(),
            "cnpj": self.cnpj,
            "inscricao_estadual": self.inscricao_estadual,
            "endereco_rua": self.endereco_rua,
            "endereco_numero": self.endereco_numero,
            "endereco_complemento": self.endereco_complemento,
            "endereco_bairro": self.endereco_bairro,
            "endereco_cidade": self.endereco_cidade,
            "endereco_estado": self.endereco_estado,
            "endereco_cep": self.endereco_cep,
            "endereco_completo": self.endereco_completo(),
            "telefone": self.telefone,
            "email": self.email,
            "site": self.site,
            "situacao_cadastral": self.situacao_cadastral,
            "api_origem": self.api_origem,
            "observacoes": self.observacoes,
            "ativo": self.ativo,
        }


class FinanceSupplierPreference(db.Model):
    """Relaciona um item ao fornecedor mais recorrente/preferido."""
    __tablename__ = "finance_fornecedor_item_preferencias"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item"), nullable=False, unique=True)
    fornecedor_id: Mapped[int] = mapped_column(ForeignKey("finance_fornecedores.id"), nullable=False)
    ultima_origem: Mapped[str | None] = mapped_column(String(40), nullable=True)
    atualizado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    item: Mapped["Item"] = relationship("Item", backref=backref("finance_supplier_preference", uselist=False))
    fornecedor: Mapped[FinanceSupplier] = relationship("FinanceSupplier")


class PotentialSupplier(db.Model):
    __tablename__ = "potential_suppliers"
    __table_args__ = (
        UniqueConstraint("source_name", "marketplace_seller_id", name="uq_potential_suppliers_source_seller"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    legal_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    cnpj: Mapped[str | None] = mapped_column(String(18), nullable=True, index=True)
    source_name: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    marketplace_seller_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    address_line: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(40), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(60), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    contact_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="capturado", index=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    updated_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    quotes: Mapped[list["ItemPotentialSupplierQuote"]] = relationship(
        "ItemPotentialSupplierQuote",
        back_populates="potential_supplier",
        cascade="all, delete-orphan",
    )
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])

    def display_address(self) -> str:
        parts = [self.address_line, self.city, self.state, self.postal_code]
        return " - ".join(str(part).strip() for part in parts if str(part or "").strip())

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "legal_name": self.legal_name,
            "cnpj": self.cnpj,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "website": self.website,
            "marketplace_seller_id": self.marketplace_seller_id,
            "address_line": self.address_line,
            "city": self.city,
            "state": self.state,
            "postal_code": self.postal_code,
            "address_display": self.display_address(),
            "phone": self.phone,
            "email": self.email,
            "contact_url": self.contact_url,
            "status": self.status,
            "confidence_score": self.confidence_score,
            "notes": self.notes,
            "metadata": dict(self.metadata_json or {}),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ItemPotentialSupplierQuote(db.Model):
    __tablename__ = "item_potential_supplier_quotes"
    __table_args__ = (
        UniqueConstraint("codigo_item", "product_url", name="uq_item_potential_quote_item_url"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item", ondelete="CASCADE"), nullable=False, index=True)
    potential_supplier_id: Mapped[int] = mapped_column(ForeignKey("potential_suppliers.id", ondelete="CASCADE"), nullable=False, index=True)
    source_name: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    offer_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    product_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="BRL")
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    price_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    unit_price_base: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    factor_to_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    uf: Mapped[str | None] = mapped_column(String(2), nullable=True)
    freight_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_status: Mapped[str] = mapped_column(String(30), nullable=False, default="capturada", index=True)
    capture_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    captured_by_matricula: Mapped[str | None] = mapped_column(ForeignKey("usuarios.matricula", ondelete="SET NULL"), nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db)

    item: Mapped["Item"] = relationship("Item", backref=backref("potential_supplier_quotes", cascade="all, delete-orphan"))
    potential_supplier: Mapped[PotentialSupplier] = relationship("PotentialSupplier", back_populates="quotes")
    captured_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[captured_by_matricula])


class CompraPeriodoFechamento(db.Model):
    """Fechamento operacional de compras por período e fornecedor."""
    __tablename__ = "compra_periodo_fechamentos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    data_inicio: Mapped[date] = mapped_column(Date, nullable=False)
    data_fim: Mapped[date] = mapped_column(Date, nullable=False)
    fornecedor_id: Mapped[int | None] = mapped_column(ForeignKey("finance_fornecedores.id"), nullable=True)
    cnpj_emitente: Mapped[str | None] = mapped_column(String(18), nullable=True)
    tipo_documento: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="fechado")
    total_documentos: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_itens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_quantidade: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    total_valor: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    fechado_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fechado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reaberto_por: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reaberto_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    fornecedor: Mapped[FinanceSupplier | None] = relationship("FinanceSupplier")


class PurchaseProjectionSummary(db.Model):
    __tablename__ = "inventory_purchase_projection_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True)
    filters_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    cart_state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    cart_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    revision_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by_matricula: Mapped[str | None] = mapped_column(
        ForeignKey("usuarios.matricula", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    updated_by_matricula: Mapped[str | None] = mapped_column(
        ForeignKey("usuarios.matricula", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_summary_id: Mapped[int | None] = mapped_column(
        ForeignKey("inventory_purchase_projection_summaries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, onupdate=TimeService.now_db, index=True)

    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])
    updated_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[updated_by_matricula])
    source_summary: Mapped["PurchaseProjectionSummary | None"] = relationship(
        "PurchaseProjectionSummary",
        remote_side=[id],
        foreign_keys=[source_summary_id],
    )
    revisions: Mapped[list["PurchaseProjectionSummaryRevision"]] = relationship(
        "PurchaseProjectionSummaryRevision",
        back_populates="summary",
        cascade="all, delete-orphan",
        order_by="PurchaseProjectionSummaryRevision.revision_number.desc()",
    )


class PurchaseProjectionSummaryRevision(db.Model):
    __tablename__ = "inventory_purchase_projection_summary_revisions"
    __table_args__ = (
        UniqueConstraint("summary_id", "revision_number", name="uq_purchase_projection_summary_revision"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    summary_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_purchase_projection_summaries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False, default="save")
    title_snapshot: Mapped[str] = mapped_column(String(160), nullable=False)
    filters_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    cart_state_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    cart_summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by_matricula: Mapped[str | None] = mapped_column(
        ForeignKey("usuarios.matricula", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, index=True)

    summary: Mapped[PurchaseProjectionSummary] = relationship("PurchaseProjectionSummary", back_populates="revisions")
    created_by: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[created_by_matricula])


class FinanceLedgerEntry(db.Model):
    """Histórico financeiro das entradas incorporadas ao almoxarifado."""
    __tablename__ = "finance_lancamentos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(ForeignKey("itens.codigo_item"), nullable=False)
    entrada_id: Mapped[int | None] = mapped_column(ForeignKey("entradas.id_entrada"), nullable=True)
    fornecedor_id: Mapped[int | None] = mapped_column(ForeignKey("finance_fornecedores.id"), nullable=True)
    usuario_matricula: Mapped[str | None] = mapped_column(String(100), nullable=True)
    categoria_nome: Mapped[str] = mapped_column(String(120), nullable=False)
    data_lancamento: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)
    quantidade: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    unidade_quantidade: Mapped[str | None] = mapped_column(String(30), nullable=True)
    quantidade_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_unitario: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_unitario_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    unidade_preco: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fator_preco_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    valor_total: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    origem_valor: Mapped[str] = mapped_column(String(40), nullable=False, default="inventario_inicial")
    tipo_documento: Mapped[str | None] = mapped_column(String(40), nullable=True)
    numero_documento: Mapped[str | None] = mapped_column(String(120), nullable=True)
    chave_acesso: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data_emissao_documento: Mapped[date | None] = mapped_column(Date, nullable=True)
    data_recebimento_documento: Mapped[date | None] = mapped_column(Date, nullable=True)
    comprovacao_status: Mapped[str] = mapped_column(String(30), nullable=False, default="sem_comprovacao")
    observacao: Mapped[str | None] = mapped_column(Text, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db)

    item: Mapped["Item"] = relationship("Item")
    entrada: Mapped["Entrada | None"] = relationship("Entrada")
    fornecedor: Mapped[FinanceSupplier | None] = relationship("FinanceSupplier")

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "codigo_item": self.codigo_item,
            "entrada_id": self.entrada_id,
            "fornecedor_id": self.fornecedor_id,
            "fornecedor_nome": self.fornecedor.nome_exibicao() if self.fornecedor else None,
            "usuario_matricula": self.usuario_matricula,
            "categoria_nome": self.categoria_nome,
            "data_lancamento": self.data_lancamento.isoformat() if self.data_lancamento else None,
            "quantidade": self.quantidade,
            "unidade_quantidade": self.unidade_quantidade,
            "quantidade_base": self.quantidade_base,
            "valor_unitario": self.valor_unitario,
            "valor_unitario_base": self.valor_unitario_base,
            "unidade_preco": self.unidade_preco,
            "fator_preco_base": self.fator_preco_base,
            "valor_total": self.valor_total,
            "origem_valor": self.origem_valor,
            "tipo_documento": self.tipo_documento,
            "numero_documento": self.numero_documento,
            "chave_acesso": self.chave_acesso,
            "data_emissao_documento": self.data_emissao_documento.isoformat() if self.data_emissao_documento else None,
            "data_recebimento_documento": self.data_recebimento_documento.isoformat() if self.data_recebimento_documento else None,
            "comprovacao_status": self.comprovacao_status,
            "observacao": self.observacao,
        }


class EquipamentoReparo(db.Model):
    """Gerenciamento de equipamentos enviados para reparo."""
    __tablename__ = "equipamentos_reparo"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo_item: Mapped[str] = mapped_column(String, ForeignKey("itens.codigo_item"), nullable=False)
    
    # Responsável e datas
    matricula_responsavel: Mapped[str] = mapped_column(String(100), ForeignKey("usuarios.matricula"), nullable=False)
    data_envio: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, server_default=func.now())
    data_retorno: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    prazo_previsto: Mapped[date | None] = mapped_column(Date, nullable=True)
    
    # Detalhes do reparo
    problema_descrito: Mapped[str] = mapped_column(Text, nullable=False)
    solucao_aplicada: Mapped[str | None] = mapped_column(Text, nullable=True)
    fornecedor_oficina: Mapped[str | None] = mapped_column(String(255), nullable=True)
    
    # Custos
    custo_estimado: Mapped[float | None] = mapped_column(Float, nullable=True)
    custo_real: Mapped[float | None] = mapped_column(Float, nullable=True)
    
    # Status: aguardando_orcamento, em_reparo, concluido, sem_conserto
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="aguardando_orcamento")
    
    # Observações adicionais
    observacoes: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    # Timestamps de auditoria
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=TimeService.now_db, server_default=func.now(), onupdate=TimeService.now_db)
    atualizado_por: Mapped[str | None] = mapped_column(String(100), ForeignKey("usuarios.matricula"), nullable=True)
    
    # Relacionamentos
    item: Mapped["Item"] = relationship("Item", backref="reparos")
    responsavel: Mapped["Usuario"] = relationship("Usuario", foreign_keys=[matricula_responsavel], backref="reparos_responsavel")
    atualizador: Mapped["Usuario"] = relationship("Usuario", foreign_keys=[atualizado_por], backref="reparos_atualizados")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "codigo_item": self.codigo_item,
            "descricao_item": self.item.descricao if self.item else None,
            "categoria": self.item.categoria if self.item else None,
            "matricula_responsavel": self.matricula_responsavel,
            "responsavel_nome": self.responsavel.name if self.responsavel else None,
            "data_envio": self.data_envio.isoformat() if self.data_envio else None,
            "data_retorno": self.data_retorno.isoformat() if self.data_retorno else None,
            "prazo_previsto": self.prazo_previsto.isoformat() if self.prazo_previsto else None,
            "problema_descrito": self.problema_descrito,
            "solucao_aplicada": self.solucao_aplicada,
            "fornecedor_oficina": self.fornecedor_oficina,
            "custo_estimado": self.custo_estimado,
            "custo_real": self.custo_real,
            "status": self.status,
            "observacoes": self.observacoes,
            "criado_em": self.criado_em.isoformat() if self.criado_em else None,
            "atualizado_em": self.atualizado_em.isoformat() if self.atualizado_em else None,
            "atualizado_por": self.atualizado_por,
        }
    
    @property
    def dias_em_reparo(self) -> int | None:
        """Calcula dias desde o envio até retorno (ou hoje se ainda em reparo)."""
        if self.data_retorno:
            return (self.data_retorno.date() - self.data_envio.date()).days
        return (TimeService.now_db().date() - self.data_envio.date()).days
    
    @property
    def status_display(self) -> str:
        """Retorna nome legível do status."""
        status_map = {
            "aguardando_orcamento": "Aguardando Orçamento",
            "em_reparo": "Em Reparo",
            "concluido": "Concluído",
            "sem_conserto": "Sem Conserto"
        }
        return status_map.get(self.status, self.status)
