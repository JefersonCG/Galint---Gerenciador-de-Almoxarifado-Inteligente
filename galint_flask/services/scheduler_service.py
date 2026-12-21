"""Serviço de agendamento de tarefas usando APScheduler."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
import tempfile
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from ..utils.time_service import TimeService

logger = logging.getLogger(__name__)


class SchedulerService:
    """Gerenciador de tarefas agendadas."""

    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self.scheduler.start()
        logger.info("APScheduler initialized")

    def schedule_nfe_distribution(self, app, hours: int = 1):
        """Agenda a consulta DF-e sem ultrapassar o intervalo mínimo da SEFAZ."""
        for job in self.scheduler.get_jobs():
            if job.id == "nfe_distribution":
                job.remove()

        self.scheduler.add_job(
            func=lambda: self._run_nfe_distribution(app),
            trigger=IntervalTrigger(hours=max(1, int(hours))),
            id="nfe_distribution",
            name="Consulta de NF-e na SEFAZ",
            replace_existing=True,
            next_run_time=datetime.now() + timedelta(seconds=45),
            max_instances=1,
            coalesce=True,
        )

    def _run_nfe_distribution(self, app) -> None:
        from .nfe_distribution_service import poll_once

        with app.app_context():
            result = poll_once()
            if not result.get("ok"):
                logger.info("Consulta NF-e não executada/concluída: %s", result.get("message"))

    def schedule_report_cleanup(self, app, days: int = 7):
        """Agenda rotina diária para apagar relatórios antigos (arquivos)."""
        for job in self.scheduler.get_jobs():
            if job.id == "cleanup_old_reports":
                job.remove()

        try:
            self.scheduler.add_job(
                func=lambda: self._run_report_cleanup_job(app, days),
                trigger=CronTrigger(hour=12, minute=0),
                id="cleanup_old_reports",
                name="Limpeza de relatórios antigos",
                replace_existing=True,
            )
            logger.info(f"Job de limpeza de relatórios agendada (limite dias={days})")
        except Exception as e:
            logger.error(f"Erro ao agendar limpeza de relatórios: {e}")

    def _run_report_cleanup_job(self, app, days: int = 7):
        """Remove arquivos de relatórios com mais de `days` dias."""
        with app.app_context():
            try:
                cutoff = TimeService.now_db() - timedelta(days=days)
                reports_dir = Path(app.instance_path) / "reports"
                temp_reports_dir = Path(tempfile.gettempdir()) / "galint_reports"
                deleted = 0
                for target_dir in (reports_dir, temp_reports_dir):
                    if not target_dir.exists():
                        continue
                    for item in target_dir.iterdir():
                        if not item.is_file():
                            continue
                        if item.suffix.lower() not in (".pdf", ".xlsx", ".jpeg", ".jpg"):
                            continue
                        try:
                            mtime = datetime.utcfromtimestamp(item.stat().st_mtime)
                        except Exception:
                            continue
                        if mtime < cutoff:
                            try:
                                item.unlink()
                                deleted += 1
                            except Exception:
                                logger.warning(f"Falha ao remover relatório: {item}")

                logger.info(
                    f"Limpeza de relatórios concluída: removidos={deleted}, dias>{days}"
                )
            except Exception as e:
                logger.error(f"Erro durante limpeza de relatórios: {e}", exc_info=True)

    def schedule_avisos_diarios(self, app):
        """Bom dia (07:50) e fim de expediente (17:00) nos Avisos, ver services/avisos_diarios.py.

        Confere a cada minuto: só envia dentro do horário e se o daquele dia ainda não saiu, então religar não envia nada
        de novo.
        """
        self.scheduler.add_job(
            func=lambda: self._run_avisos_diarios(app),
            trigger=CronTrigger(minute="*"),
            id="avisos_diarios",
            name="Bom dia e fim de expediente nos Avisos",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        logger.info("Avisos diários agendados (bom dia 07:50, fim de expediente 17:00)")

    def _run_avisos_diarios(self, app) -> None:
        from ..extensions import db
        from .avisos_diarios import enviar_avisos_do_horario

        with app.app_context():
            try:
                enviar_avisos_do_horario()
            except Exception as e:
                db.session.rollback()
                logger.error(f"Erro nos avisos diários: {e}", exc_info=True)
            finally:
                db.session.remove()

    def get_scheduled_jobs(self) -> list[dict]:
        """Retorna lista de jobs agendados."""
        jobs = []
        for job in self.scheduler.get_jobs():
            jobs.append({
                "id": job.id,
                "name": job.name,
                "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
                "trigger": str(job.trigger),
            })
        return jobs

    def shutdown(self):
        """Desliga o scheduler."""
        if self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("APScheduler shut down")
