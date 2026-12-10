"""Read explicit and implicit SYLK cell coordinates without splitting quoted text."""
import re


def parts(line):
    start = 0
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ';' and not quoted:
            yield line[start:index]
            start = index + 1
    yield line[start:]


def cells(text):
    # Un registro F (formato) con X/Y tambien mueve la posicion: la C siguiente sin coordenadas va
    # ahi. Sin esto, una fila que empieza con "F;...;Y125;X1" se mezclaba con la anterior (por
    # ejemplo el objeto general 124 "Solicitar pareja" desaparecia del catalogo).
    y, x = 0, 0
    placed = False
    for line_number, line in enumerate(text.splitlines()):
        if not line.startswith(("C;", "F;")):
            continue
        fields = list(parts(line))[1:]
        coordinates = {field[0]: int(field[1:]) for field in fields if re.fullmatch(r"[XY]\d+", field)}
        if line.startswith("F;"):
            if coordinates:
                if "Y" in coordinates:
                    y = coordinates["Y"]
                x = coordinates.get("X", 1 if "Y" in coordinates else x)
                placed = True
            continue
        if "Y" in coordinates:
            y = coordinates["Y"]
        if "X" in coordinates:
            x = coordinates["X"]
        elif "Y" in coordinates:
            x = 1
        elif not placed:
            x += 1
        placed = False
        for field in fields:
            if field.startswith("K"):
                value = field[1:]
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    value = value[1:-1].replace('""', '"')
                yield line_number, y, x, value
                break


def rows(text):
    table = {}
    for _, y, x, value in cells(text):
        table.setdefault(y, {})[x] = value
    return [row for _, row in sorted(table.items())]
