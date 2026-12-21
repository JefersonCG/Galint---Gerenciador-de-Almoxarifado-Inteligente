"""Service para gerenciamento de retirada temporária de ferramentas."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import and_, or_

from ..extensions import db
from ..models import EquipamentoReparo, Item, RetiradaFerramenta, Usuario


def _invalidate_tool_runtime_views() -> None:
    try:
        from .inventory import inventory_service

        inventory_service.invalidate_realtime_views()
    except Exception:
        pass


class FerramentasService:
    """Gerencia retiradas temporárias de ferramentas com controle de devolução."""
    
    def _calcular_saldo_disponivel(self, codigo_item: str) -> float:
        """Calcula saldo disponível descontando ferramentas em uso.
        
        Saldo disponível = Saldo total - Quantidade comprometida (retiradas ativas)
        """
        item = Item.query.get(codigo_item)
        if not item:
            return 0.0
        
        # Saldo total no estoque
        saldo_total = item.get_saldo_atual()
        
        # Quantidade atualmente em uso (retiradas ativas)
        from sqlalchemy import func
        quantidade_em_uso = db.session.query(
            func.coalesce(func.sum(RetiradaFerramenta.quantidade), 0)
        ).filter(
            RetiradaFerramenta.codigo_item == codigo_item,
            RetiradaFerramenta.status.in_(['em_uso', 'atrasada', 'para_reparo'])
        ).scalar() or 0.0
        
        saldo_disponivel = saldo_total - quantidade_em_uso
        return max(0.0, saldo_disponivel)  # Nunca retornar negativo

    def _has_open_repair(self, codigo_item: str) -> bool:
        return (
            db.session.query(EquipamentoReparo.id)
            .filter(EquipamentoReparo.codigo_item == codigo_item)
            .filter(EquipamentoReparo.status.in_(["aguardando_orcamento", "em_reparo"]))
            .first()
            is not None
        )
    
    def retirar_ferramenta(
        self,
        *,
        codigo_item: str,
        matricula: str,
        quantidade: int = 1,
        local_servico: str | None = None,
        observacao: str | None = None,
        dias_previstos: int = 0,
    ) -> int:
        """Registra retirada de ferramenta."""
        # Valida item
        item = Item.query.get(codigo_item)
        if not item:
            raise ValueError("Ferramenta não encontrada")
        
        # Valida usuário
        usuario = Usuario.query.get(matricula)
        if not usuario:
            raise ValueError("Usuário não encontrado")

        if self._has_open_repair(codigo_item):
            raise ValueError("Ferramenta indisponível para retirada: item em reparo.")
        
        try:
            quantidade_int = int(quantidade)
        except (TypeError, ValueError):
            raise ValueError("Quantidade inválida")

        if quantidade_int < 1:
            raise ValueError("Quantidade deve ser maior que zero")

        from .inventory import inventory_service

        inventory_service._ensure_tool_withdrawal_limit(codigo_item, matricula, quantidade_int)

        # CRÍTICO: Verifica saldo disponível DESCONTANDO ferramentas já retiradas
        saldo_disponivel = self._calcular_saldo_disponivel(codigo_item)
        if saldo_disponivel < quantidade_int:
            # Informar quantas estão em uso para diagnóstico
            from sqlalchemy import func
            comprometido = db.session.query(
                func.coalesce(func.sum(RetiradaFerramenta.quantidade), 0)
            ).filter(
                RetiradaFerramenta.codigo_item == codigo_item,
                RetiradaFerramenta.status.in_(['em_uso', 'atrasada', 'para_reparo'])
            ).scalar() or 0
            
            raise ValueError(
                f"Saldo insuficiente. Disponível: {int(saldo_disponivel)} "
                f"(Comprometido: {int(comprometido)}, Total físico: {int(item.get_saldo_atual())})"
            )
        
        # Calcula data prevista de devolução
        data_prevista = None
        if dias_previstos > 0:
            data_prevista = date.today() + timedelta(days=dias_previstos)
        else:
            # Padrão: mesmo dia (até meia-noite)
            data_prevista = date.today()
        
        # Cria registro
        retirada = RetiradaFerramenta(
            codigo_item=codigo_item,
            matricula=matricula,
            quantidade=quantidade_int,
            local_servico=local_servico,
            observacao=observacao,
            data_prevista_devolucao=data_prevista,
            status='em_uso',
        )
        
        db.session.add(retirada)
        db.session.commit()
        _invalidate_tool_runtime_views()

        # Atualizar status de atrasadas automaticamente
        self._atualizar_status_atrasadas()
        
        return retirada.id

    def devolver_ferramenta(
        self,
        retirada_id: int,
        observacao: str | None = None,
        *,
        devolvedor_matricula: str | None = None,
    ):
        """Registra devolução de ferramenta."""
        retirada = RetiradaFerramenta.query.get(retirada_id)
        if not retirada:
            raise ValueError("Retirada não encontrada")
        
        if retirada.status == 'devolvida':
            raise ValueError("Ferramenta já foi devolvida")
        
        if retirada.status == 'para_reparo':
            raise ValueError("Ferramenta está marcada para reparo")
        
        devolvedor = str(devolvedor_matricula or retirada.matricula).strip()
        if devolvedor != str(retirada.matricula or "").strip():
            titular_usuario = Usuario.query.get(retirada.matricula)
            devolvedor_usuario = Usuario.query.get(devolvedor)
            titular_nome = titular_usuario.nome if titular_usuario else retirada.matricula
            devolvedor_nome = devolvedor_usuario.nome if devolvedor_usuario else devolvedor
            observacao = " | ".join(
                part for part in (
                    f"Retirado por: {titular_nome}",
                    f"Devolvido por: {devolvedor_nome}",
                    observacao,
                ) if part
            )
        retirada.registrar_devolucao(observacao)
        db.session.commit()
        _invalidate_tool_runtime_views()

    
    def marcar_para_reparo(self, retirada_id: int, observacao: str):
        """Marca ferramenta para reparo."""
        if not observacao or not observacao.strip():
            raise ValueError("Informe o motivo do reparo")
        
        retirada = RetiradaFerramenta.query.get(retirada_id)
        if not retirada:
            raise ValueError("Retirada não encontrada")
        
        if retirada.status == 'devolvida':
            raise ValueError("Ferramenta já foi devolvida")
        
        retirada.marcar_para_reparo(observacao)
        db.session.commit()
        _invalidate_tool_runtime_views()
    
    def listar_em_uso(self) -> list[dict[str, Any]]:
        """Lista ferramentas ainda em uso (independente da data)."""
        retiradas = (
            RetiradaFerramenta.query
            .filter(RetiradaFerramenta.status == 'em_uso')
            .order_by(RetiradaFerramenta.data_retirada.desc())
            .all()
        )
        return [r.to_dict() for r in retiradas]
    
    def listar_atrasadas(self) -> list[dict[str, Any]]:
        """Lista ferramentas não devolvidas (atrasadas)."""
        self._atualizar_status_atrasadas()
        
        retiradas = (
            RetiradaFerramenta.query
            .filter(RetiradaFerramenta.status == 'atrasada')
            .order_by(RetiradaFerramenta.data_retirada.asc())
            .all()
        )
        return [r.to_dict() for r in retiradas]
    
    def listar_para_reparo(self) -> list[dict[str, Any]]:
        """Lista ferramentas marcadas para reparo."""
        retiradas = (
            RetiradaFerramenta.query
            .filter(RetiradaFerramenta.status == 'para_reparo')
            .order_by(RetiradaFerramenta.updated_at.desc())
            .all()
        )
        return [r.to_dict() for r in retiradas]
    
    def listar_todas(self, limit: int = 100) -> list[dict[str, Any]]:
        """Lista todas as retiradas recentes."""
        retiradas = (
            RetiradaFerramenta.query
            .order_by(RetiradaFerramenta.data_retirada.desc())
            .limit(limit)
            .all()
        )
        return [r.to_dict() for r in retiradas]
    
    def obter_estatisticas(self) -> dict[str, int]:
        """Retorna estatísticas do painel."""
        self._atualizar_status_atrasadas()

        em_uso = (
            RetiradaFerramenta.query
            .filter(RetiradaFerramenta.status == 'em_uso')
            .count()
        )
        
        atrasadas = (
            RetiradaFerramenta.query
            .filter(RetiradaFerramenta.status == 'atrasada')
            .count()
        )
        
        para_reparo = (
            RetiradaFerramenta.query
            .filter(RetiradaFerramenta.status == 'para_reparo')
            .count()
        )
        
        return {
            'em_uso': em_uso,
            'atrasadas': atrasadas,
            'para_reparo': para_reparo,
        }
    
    def _atualizar_status_atrasadas(self):
        """Atualiza automaticamente o status de ferramentas atrasadas."""
        hoje = date.today()
        
        # Atualiza para atrasada: retiradas antes de hoje que ainda não foram devolvidas
        retiradas_antigas = (
            RetiradaFerramenta.query
            .filter(
                and_(
                    RetiradaFerramenta.status == 'em_uso',
                    db.func.date(RetiradaFerramenta.data_retirada) < hoje,
                )
            )
            .all()
        )
        
        for retirada in retiradas_antigas:
            retirada.status = 'atrasada'
        
        if retiradas_antigas:
            db.session.commit()


# Singleton instance
ferramentas_service = FerramentasService()
