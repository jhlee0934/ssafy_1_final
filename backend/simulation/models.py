from django.db import models

# 명세서 1: 계산 응답의 method. 조정안이나 평가 방식이 바뀌어 다시 돌리면 판을 올린다
METHOD = "sim@1"


class Simulation(models.Model):
    """2020년부터 서비스 조정안을 따랐다면(JMC-76). 성향 × 시드 × 점검 주기 × 변형마다 한 행이다."""
    risk_profile = models.CharField(max_length=10)
    seed_krw = models.BigIntegerField()
    check_months = models.SmallIntegerField()  # 조정 안 함(hold)은 0
    variant = models.CharField(max_length=10)  # managed, hold, index
    start = models.DateField()
    end = models.DateField()
    method = models.CharField(max_length=60)
    # 점검일마다의 조정안 요약과 적용 뒤 보유. 화면이 한 번에 읽어 표로 나누지 않는다
    checks = models.JSONField()
    series = models.JSONField()
    summary = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "simulation"
        constraints = [models.UniqueConstraint(fields=["risk_profile", "seed_krw", "check_months", "variant"],
                                               name="uq_simulation_key")]
