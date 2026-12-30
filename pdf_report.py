"""Geração de relatório PDF A4 em uma única página."""
import html
import re

from pdf_layout import LayoutA4, LAYOUT_PADRAO


def _quebrar_linhas(texto: str, max_chars: int) -> list[str]:
    linhas = []
    for linha in texto.splitlines() or ["Resumo HTTP"]:
        linha = re.sub(r"</?b>", "", linha)
        linha = html.unescape(linha)
        while len(linha) > max_chars:
            ponto = linha.rfind(" ", 0, max_chars + 1)
            if ponto < max_chars // 2:
                ponto = max_chars
            linhas.append(linha[:ponto])
            linha = linha[ponto:].lstrip()
        linhas.append(linha)
    return linhas


def _limpar_texto(texto: str) -> str:
    texto = texto.replace("\ufffd", "")
    texto = re.sub(r"[^\x20-\x7E\u00A0-\u024F\u2013\u2014\u2026]", "", texto)
    return texto


def _cp1252(texto: str) -> str:
    texto = _limpar_texto(texto)
    try:
        return texto.encode("cp1252", "replace").decode("latin-1")
    except UnicodeEncodeError:
        return texto.encode("latin-1", "replace").decode("latin-1")


def _escape_pdf(texto: str) -> str:
    texto = _cp1252(texto)
    return (
        texto.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def _rgb(hex_cor: str) -> str:
    valor = hex_cor.lstrip("#")
    return " ".join(
        f"{int(valor[i:i + 2], 16) / 255:.3f}"
        for i in range(0, 6, 2)
    )


def _linha(comandos: list[str], x1: float, y1: float, x2: float, y2: float,
           cor: str, largura: float = 0.6) -> None:
    comandos.extend([
        f"{_rgb(cor)} RG",
        f"{largura:.1f} w",
        f"{x1:.1f} {y1:.1f} m",
        f"{x2:.1f} {y2:.1f} l",
        "S",
    ])


def _retangulo(comandos: list[str], x: float, y: float, largura: float,
               altura: float, cor: str) -> None:
    comandos.extend([
        f"{_rgb(cor)} rg",
        f"{x:.1f} {y:.1f} {largura:.1f} {altura:.1f} re",
        "f",
    ])


def _texto(comandos: list[str], texto: str, x: float, y: float,
           tamanho: float = 9.5, cor: str = "#263238",
           fonte: str = "F1", negrito: bool = False) -> None:
    comandos.extend([
        "BT",
        f"/{'F2' if negrito else fonte} {tamanho:.1f} Tf",
        f"{_rgb(cor)} rg",
        f"{x:.1f} {y:.1f} Td",
        f"({_escape_pdf(texto)}) Tj",
        "ET",
    ])


def _texto_multiplas_linhas(
    comandos: list[str],
    linhas: list[str],
    x: float,
    y: float,
    max_chars: int,
    tamanho: float = 9.5,
    entrelinha: float = 12.0,
    cor: str = "#263238",
) -> float:
    cursor = y
    for linha in linhas:
        quebradas = _quebrar_linhas(linha, max_chars)
        for parte in quebradas:
            _texto(comandos, parte, x, cursor, tamanho, cor)
            cursor -= entrelinha
    return cursor


def _to_unicode_cmap() -> bytes:
    pares = []
    for codigo in range(0x20, 0x100):
        if codigo in {0x7F, 0x81, 0x8D, 0x8F, 0x90, 0x9D}:
            continue
        try:
            caractere = bytes([codigo]).decode("cp1252")
        except UnicodeDecodeError:
            continue
        pares.append(f"<{codigo:02X}> <{ord(caractere):04X}>")
    corpo = "\n".join(pares)
    cm = (
        "/CIDInit /ProcSet findresource begin\n"
        "12 dict begin\n"
        "begincmap\n"
        "/CMapName /WinAnsiEncoding def\n"
        "/CMapType 2 def\n"
        "1 begincodespacerange\n"
        "<20> <FF>\n"
        "endcodespacerange\n"
        f"{len(pares)} beginbfchar\n"
        f"{corpo}\n"
        "endbfchar\n"
        "endcmap\n"
        "CMapName currentdict /CMap defineresource pop\n"
        "end\n"
        "end\n"
    )
    return cm.encode("ascii")


def gerar_pdf(texto: str, layout: LayoutA4 = LAYOUT_PADRAO) -> bytes:
    linhas = [html.unescape(re.sub(r"</?b>", "", linha)).strip()
              for linha in texto.splitlines()]
    linhas = [linha for linha in linhas if linha]

    titulo = linhas[0] if linhas else "Resumo HTTP"
    gerado = next((linha for linha in linhas if linha.startswith("Gerado em:")), "")
    periodo = next((linha for linha in linhas if linha.startswith("Período")), "")

    secoes: dict[str, list[str]] = {}
    secao_atual = "CORPO"
    secoes[secao_atual] = []
    for linha in linhas[1:]:
        if linha.upper() in {
            "STATUS DO ZABBIX",
            "EVENTOS DO ZABBIX",
            "ESTADO DOS LINKS HTTP",
        }:
            secao_atual = linha.upper()
            secoes.setdefault(secao_atual, [])
        elif linha not in {gerado, periodo}:
            secoes[secao_atual].append(linha)

    paginas = [1]

    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + b" ".join(f"{6 + i * 2} 0 R".encode("ascii") for i in range(len(paginas)))
        + f"] /Count {len(paginas)} >>".encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding /ToUnicode 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding /ToUnicode 5 0 R >>",
    ]
    cmap = _to_unicode_cmap()
    objetos.append(b"<< /Type /CMap /Length " + str(len(cmap)).encode("ascii")
                   + b" >>\nstream\n" + cmap + b"\nendstream")

    indice = 0
    if True:
        comandos: list[str] = []
        x = layout.margem_esq
        largura = layout.largura - layout.margem_esq - layout.margem_dir

        _retangulo(comandos, 0, layout.altura - 8, layout.largura, 8, "#132F4C")
        _texto(comandos, titulo, x, 786, 18, "#132F4C", negrito=True)
        _linha(comandos, x, 766, x + largura, 766, "#D9E2EC", 0.8)

        y_meta = 746
        if gerado:
            _texto(comandos, gerado, x, y_meta, 8.5, "#5F6B7A")
        if periodo:
            _texto(comandos, periodo, x + largura - 170, y_meta, 8.5, "#5F6B7A")

        y = 724

        status = secoes.get("STATUS DO ZABBIX", [])
        if status:
            _texto(comandos, "STATUS DO ZABBIX", x, y, 9.5, "#132F4C", negrito=True)
            y -= 18
            resumo = [linha for linha in status if re.match(r"^(Resumo|Disaster|High|Average|Medium|Low|Warning|Information|Not classified|Total|Mais críticos|•)", linha)]
            card_linhas = [linha for linha in resumo if not linha.startswith("•") and
                           not linha.startswith("Resumo de")]
            criticos = [linha for linha in status if linha.startswith("•")]
            card_x = x
            card_y = y - 62
            _retangulo(comandos, card_x, card_y, largura, 62, "#F5F7FA")
            _linha(comandos, card_x, card_y, card_x + largura, card_y, "#E5EAF0", 0.6)
            y_card = y - 18
            col = 0
            for linha in card_linhas:
                if ":" in linha:
                    chave, valor = linha.split(":", 1)
                    if chave.strip() in {"Disaster", "High", "Average", "Medium", "Low", "Warning", "Information", "Not classified"}:
                        xx = card_x + 18 + col * 92
                        _texto(comandos, chave.strip().upper(), xx, y_card, 7.5, "#7A8693")
                        _texto(comandos, valor.strip(), xx, y_card - 16, 13, "#132F4C", negrito=True)
                        col += 1
                elif linha.startswith("Total"):
                    _texto(comandos, "TOTAL", card_x + 18 + col * 92, y_card, 7.5, "#7A8693")
                    _texto(comandos, linha.split(":", 1)[-1].strip(), card_x + 18 + col * 92, y_card - 16, 13, "#132F4C", negrito=True)
                    col += 1
            if criticos:
                critico_x = card_x + 18 + min(col, 5) * 92
                _texto(comandos, "MAIS CRÍTICOS", critico_x, y_card, 7.5, "#7A8693")
                yy = y_card - 16
                for critico in criticos[:2]:
                    _texto(comandos, critico.lstrip("• ").strip(), critico_x, yy, 8.5, "#263238")
                    yy -= 13
            y = card_y - 18

        eventos = secoes.get("EVENTOS DO ZABBIX", [])
        if eventos:
            _texto(comandos, "EVENTOS DO ZABBIX", x, y, 9.5, "#132F4C", negrito=True)
            y -= 16
            i = 0
            while i < len(eventos):
                linha = eventos[i]
                if re.match(r"^\d{2}/\d{2}", linha):
                    cab = re.sub(r"\s+[–—]\s+", " - ", linha)
                    partes = cab.split(" - ", 2)
                    horario = partes[0].strip() if partes else ""
                    estado = " - ".join(partes[1:]).strip() if len(partes) > 1 else ""
                    descricao = eventos[i + 1].strip() if i + 1 < len(eventos) else ""
                    host = eventos[i + 2].strip() if i + 2 < len(eventos) and eventos[i + 2].startswith("Host:") else ""
                    is_resolve = "Resolvido" in estado or "recuper" in estado.lower()
                    cor = "#2E7D62" if is_resolve else "#B54A52"
                    fundo = "#EEF7F3" if is_resolve else "#FAF0F1"

                    row_h = 46
                    _retangulo(comandos, x, y - row_h + 4, largura, row_h - 4, fundo)
                    _retangulo(comandos, x, y - row_h + 4, 4, row_h - 4, cor)
                    _texto(comandos, horario, x + 16, y - 13, 8.5, "#132F4C", negrito=True)
                    _texto(comandos, estado.upper(), x + 112, y - 13, 7.5, cor, negrito=True)
                    _texto(comandos, descricao, x + 16, y - 29, 9.5, "#263238", negrito=True)
                    if host:
                        _texto(comandos, host, x + largura - 155, y - 29, 8, "#5F6B7A")
                    y -= row_h + 7
                    i += 3 if host else 2
                else:
                    if not linha.startswith("Eventos"):
                        _texto(comandos, linha, x + 16, y - 10, 8.5, "#5F6B7A")
                        y -= 13
                    i += 1

        links = secoes.get("ESTADO DOS LINKS HTTP", [])
        if links:
            _texto(comandos, "ESTADO DOS LINKS HTTP", x, y - 3, 9.5, "#132F4C", negrito=True)
            y -= 19
            for linha in links:
                if linha.startswith("Links HTTP") or re.match(r"^No ar:", linha):
                    if not linha.startswith("Links HTTP"):
                        _texto(comandos, linha, x, y - 9, 8.5, "#5F6B7A")
                        y -= 13
                    continue
                _retangulo(comandos, x, y - 23, largura, 25, "#F7F9FB")
                fora = "FORA" in linha.upper() or "timeout" in linha.lower()
                cor = "#B54A52" if fora else "#2E7D62"
                _retangulo(comandos, x, y - 23, 4, 25, cor)
                _texto(comandos, linha, x + 14, y - 14, 8.5, "#263238")
                y -= 29

        if layout.rodape:
            _linha(comandos, x, 34, x + largura, 34, "#D9E2EC", 0.6)
            _texto(comandos, layout.rodape_texto, x, 18, 7.5, "#7A8693")
            _texto(comandos, "Página 1 / 1", x + largura - 58, 18, 7.5, "#7A8693")

        stream = "\n".join(comandos).encode("latin-1")
        objetos.extend([
            (
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 "
                + f"{layout.largura:g} {layout.altura:g}".encode("ascii")
                + b"] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                + f"/Contents {7 + indice * 2} 0 R >>".encode("ascii")
            ),
            b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
            + stream + b"\nendstream",
        ])

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for numero, objeto in enumerate(objetos, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{numero} 0 obj\n".encode("ascii"))
        pdf.extend(objeto)
        pdf.extend(b"\nendobj\n")

    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(pdf)
