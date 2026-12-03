"""Pruebas T01–T14 de time.md §10.2 sobre el evaluador de referencia.

Los ids de franja siguen R012: LUNES MATUTINO 1 h = 1–7 (07…13 h), 2 h = 8–13;
VESPERTINO 1 h = 14–20 (14…20 h), 2 h = 21–26; MARTES empieza en 27.
"""

from conftest import A101, B201, docentes, sesion

from horario_cpsat.dominio import HardSoftScore
from horario_cpsat.evaluador import evaluar
from horario_cpsat.reglas import Reglas


def score(sesiones, docentes_=None, reglas=None) -> str:
    return str(evaluar(sesiones, docentes_ or docentes("D1", "D2"), reglas).score)


def disp(dia_bloques: dict) -> dict:
    return {dia: [{"inicio": i, "fin": f} for i, f in bloques] for dia, bloques in dia_bloques.items()}


def test_t01_conflicto_de_salon():
    s = [sesion(1, 1, grupo="G1", docente="D1"), sesion(2, 1, grupo="G2", docente="D2")]
    ev = evaluar(s, docentes("D1", "D2"))
    assert ev.coincidencias["R001"] == 1 and ev.coincidencias["R008"] == 1
    assert str(ev.score) == "-1hard/-1soft"
    assert ev.explicar() == [
        ("Conflicto de salón", "-1hard/0soft"),
        ("Distribución de grupos por salón", "0hard/-1soft"),
    ]


def test_t02_tocarse_no_es_solaparse():
    s = [sesion(1, 1, grupo="G1", docente="D1"), sesion(2, 2, grupo="G2", docente="D2")]
    assert score(s) == "0hard/-1soft"


def test_t03_solape_entre_duraciones_mixtas():
    s = [sesion(1, 8, grupo="G1", docente="D1"), sesion(2, 2, grupo="G2", docente="D2")]
    assert score(s) == "-1hard/-1soft"


def test_t04_conflicto_de_docente():
    s = [sesion(1, 1, A101, grupo="G1"), sesion(2, 1, B201, grupo="G2")]
    assert score(s) == "-1hard/0soft"


def test_t05_fuera_de_turno():
    assert score([sesion(1, 14, turno="MATUTINO")]) == "0hard/-1soft"


def test_t06_duracion_invalida():
    assert score([sesion(1, 8, duracion=1)]) == "-1hard/0soft"


def test_t07_disponibilidad_contencion_cerrada():
    d = docentes("D1", disponibilidad=disp({"LUNES": [("07:00", "09:00")]}))
    assert score([sesion(1, 2)], d) == "0hard/0soft"  # 08–09
    assert score([sesion(1, 3)], d) == "0hard/-1soft"  # 09–10


def test_t07c_bloques_contiguos_no_se_fusionan():
    d = docentes("D1", disponibilidad=disp({"LUNES": [("07:00", "08:00"), ("08:00", "09:00")]}))
    assert score([sesion(1, 8)], d) == "0hard/-1soft"


def test_t07d_dia_ausente():
    d = docentes("D1", disponibilidad=disp({"MARTES": [("07:00", "21:00")]}))
    assert score([sesion(1, 1)], d) == "0hard/-1soft"


def test_r005_sin_docente_con_ese_nombre_no_penaliza():
    d = docentes("OTRO", disponibilidad=disp({}))
    assert score([sesion(1, 1)], d) == "0hard/0soft"


def test_t08a_maximo_horas_materia():
    s = [
        sesion(1, 8, materia="X", duracion=2),
        sesion(2, 10, materia="X", duracion=2),
        sesion(3, 5, materia="X", duracion=1),
    ]
    assert score(s) == "0hard/-3soft"


def test_t08b_tres_sesiones_de_una_hora_no_penalizan():
    s = [sesion(i, i, materia="X") for i in (1, 2, 3)]
    assert score(s) == "0hard/0soft"


def test_t08c_r006_mezcla_grupos():
    s = [
        sesion(1, 8, A101, grupo="G1", docente="D1", materia="X"),
        sesion(2, 4, B201, grupo="G2", docente="D2", materia="X"),
    ]
    assert score(s) == "0hard/-1soft"


def test_t09_grupo_en_varios_salones():
    tres_y_uno = [sesion(1, 1), sesion(2, 27), sesion(3, 53), sesion(4, 79, B201)]
    dos_y_dos = [sesion(1, 1), sesion(2, 27), sesion(3, 53, B201), sesion(4, 79, B201)]
    assert score(tres_y_uno) == "0hard/-3soft"
    assert score(dos_y_dos) == "0hard/-4soft"


def test_t10_distribucion_independiente_de_la_hora():
    s = [sesion(i, ts, grupo="G1", docente=f"D{i}") for i, ts in ((1, 1), (2, 2), (3, 3))]
    s += [sesion(i, ts, grupo="G2", docente=f"D{i}") for i, ts in ((4, 15), (5, 16))]
    assert score(s, docentes(*(f"D{i}" for i in range(1, 6)))) == "0hard/-6soft"


def test_t11_cambio_de_salon_consecutivo_duplica_r007():
    assert score([sesion(1, 1, A101), sesion(2, 2, B201)]) == "0hard/-2soft"
    assert score([sesion(1, 1, A101), sesion(2, 3, B201)]) == "0hard/-1soft"  # hueco


def test_t12_grupo_simultaneo_no_es_duro_sin_s001():
    s = [sesion(1, 1, A101, docente="D1"), sesion(2, 1, B201, docente="D2")]
    assert score(s) == "0hard/-1soft"
    assert score(s, reglas=Reglas(conflicto_grupo=True)) == "-1hard/-1soft"


def test_t13_turno_y_disponibilidad_se_compensan():
    d = docentes("D1", disponibilidad=disp({"LUNES": [("13:00", "21:00")]}))
    assert score([sesion(1, 15, turno="MATUTINO")], d) == "0hard/-1soft"  # A: fuera de turno
    assert score([sesion(1, 2, turno="MATUTINO")], d) == "0hard/-1soft"  # B: no disponible
    assert score([sesion(1, 7, turno="MATUTINO")], d) == "0hard/0soft"  # C: 13–14


def test_t14_orden_lexicografico():
    assert HardSoftScore(0, -1000) > HardSoftScore(-1, 0)
    assert HardSoftScore(0, -1000).is_feasible() and not HardSoftScore(-1, 0).is_feasible()


def test_niveles_configurables():
    reglas = Reglas(turno_duro=True, disponibilidad_dura=True)
    d = docentes("D1", disponibilidad=disp({}))
    assert score([sesion(1, 14, turno="MATUTINO")], d, reglas) == "-2hard/0soft"


def test_sesiones_sin_asignar_no_participan():
    s = sesion(1, 1)
    s.salon = None
    assert score([s, sesion(2, 1, grupo="G2", docente="D2")]) == "0hard/0soft"
