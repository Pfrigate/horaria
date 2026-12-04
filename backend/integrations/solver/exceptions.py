class SolverIntegrationError(Exception):
    """Error base de la capa de integración."""


class SolverValidationError(SolverIntegrationError):
    """Los datos de entrada no son válidos para el motor. `report` describe los problemas."""

    def __init__(self, report):
        self.report = report
        super().__init__("; ".join(i.message for i in report.errors[:5]))


class SolverExecutionError(SolverIntegrationError):
    """El motor lanzó una excepción inesperada."""


class InvalidSolverOptions(SolverIntegrationError, ValueError):
    pass
