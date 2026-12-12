"""Preserve the chosen renderer, add native notes formatting and readable chart backing data."""
import io
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

base = Path(__file__).parent
spec = json.loads((base / 'deck.json').read_text(encoding='utf-8'))
ns = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      's': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
      'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
      'p14': 'http://schemas.microsoft.com/office/powerpoint/2010/main'}
for prefix, uri in ns.items():
    ET.register_namespace(prefix, uri)

def xml(data):
    return ET.tostring(data, encoding='utf-8', xml_declaration=True)

def note_paragraph(text, bold=False, bullet=False):
    p = ET.Element('{'+ns['a']+'}p')
    if bullet:
        props = ET.SubElement(p, '{'+ns['a']+'}pPr', marL='228600', indent='-114300')
        ET.SubElement(props, '{'+ns['a']+'}buChar', char='•')
    run = ET.SubElement(p, '{'+ns['a']+'}r')
    props = ET.SubElement(run, '{'+ns['a']+'}rPr', lang='ru-RU', sz='1200', b=str(int(bold)))
    ET.SubElement(props, '{'+ns['a']+'}latin', typeface='Arial')
    ET.SubElement(run, '{'+ns['a']+'}t').text = text
    return p

def prepare_workbook(data):
    with ZipFile(io.BytesIO(data)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    sheet = ET.fromstring(parts['xl/worksheets/sheet1.xml'])
    sheet.attrib.pop('{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable', None)
    sheet_data = sheet.find('s:sheetData', ns)
    for cell in sheet_data.findall('.//s:c', ns):
        cell.set('s', '1' if cell.get('r') in ('B2', 'B3', 'B4', 'B5') else '0')
    last = max(int(row.attrib['r']) for row in sheet_data)
    number = last + 2
    row = ET.SubElement(sheet_data, '{'+ns['s']+'}row', r=str(number), ht='45', customHeight='1')
    cell = ET.SubElement(row, '{'+ns['s']+'}c', r=f'A{number}', t='inlineStr', s='2')
    inline = ET.SubElement(cell, '{'+ns['s']+'}is')
    ET.SubElement(inline, '{'+ns['s']+'}t').text = (
        'Source: Human evaluation snapshot 2026-12-06; '
        'artifacts/human_evaluation/summary.json, sentiment.label_comment.test. '
        'Macro-F1 over classes -1/0/+1, 44 test comments; one reviewer, partial sample.')
    dim = sheet.find('s:dimension', ns)
    if dim is not None:
        dim.set('ref', f'A1:E{number}')
    cols = sheet.find('s:cols', ns)
    if cols is None:
        cols = ET.Element('{'+ns['s']+'}cols')
        sheet.insert(list(sheet).index(sheet_data), cols)
    else:
        cols.clear()
    ET.SubElement(cols, '{'+ns['s']+'}col', min='1', max='1', width='28', customWidth='1')
    ET.SubElement(cols, '{'+ns['s']+'}col', min='2', max='2', width='26', customWidth='1')
    merge = ET.Element('{'+ns['s']+'}mergeCells', count='1')
    ET.SubElement(merge, '{'+ns['s']+'}mergeCell', ref=f'A{number}:D{number+1}')
    sheet.insert(list(sheet).index(sheet_data) + 1, merge)
    ET.SubElement(sheet_data, '{'+ns['s']+'}row', r=str(number+1), ht='30', customHeight='1')
    parts['xl/worksheets/sheet1.xml'] = xml(sheet)
    styles = ET.fromstring('''<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
      <numFmts count="1"><numFmt numFmtId="164" formatCode="0.000"/></numFmts>
      <fonts count="1"><font><sz val="11"/><name val="Arial"/></font></fonts>
      <fills count="2"><fill><patternFill patternType="none"/></fill>
        <fill><patternFill patternType="gray125"/></fill></fills>
      <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
      <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
      <cellXfs count="3">
        <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyFont="1"/>
        <xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/>
        <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1">
          <alignment wrapText="1" vertical="top"/></xf>
      </cellXfs>
      <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
    </styleSheet>''')
    parts['xl/styles.xml'] = xml(styles)
    out = io.BytesIO()
    with ZipFile(out, 'w', compression=ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    return out.getvalue()

with ZipFile(base / 'draft.pptx') as source:
    parts = {name: source.read(name) for name in source.namelist()}
ct_ns = 'http://schemas.openxmlformats.org/package/2006/content-types'
ET.register_namespace('', ct_ns)
content_types = ET.fromstring(parts['[Content_Types].xml'])
for entry in list(content_types):
    if 'PartName' in entry.attrib and entry.get('PartName').lstrip('/') not in parts:
        content_types.remove(entry)
parts['[Content_Types].xml'] = xml(content_types)
with ZipFile(base / 'prepared.pptx', 'w', compression=ZIP_DEFLATED) as output:
    for name, data in parts.items():
        if name.startswith('ppt/embeddings/') and name.endswith('.xlsx'):
            data = prepare_workbook(data)
        elif name.endswith('.xml') and name != '[Content_Types].xml':
            element = ET.fromstring(data)
            # The selected skill uses quarter points. Quantize to half points without changing its layout.
            for props in element.iter():
                if (props.tag in ('{'+ns['a']+'}rPr', '{'+ns['a']+'}defRPr', '{'+ns['a']+'}endParaRPr')
                        and 'sz' in props.attrib):
                    props.set('sz', str(round(int(props.attrib['sz']) / 50) * 50))
            if name.startswith('ppt/slides/slide'):
                number = int(Path(name).stem.removeprefix('slide'))
                slide = spec['slides'][number - 1]
                for shape in element.findall('.//p:sp', ns):
                    text = '\n'.join(''.join(p.itertext()) for p in shape.findall('p:txBody/a:p', ns))
                    # itertext includes only authored text in these renderer paragraphs.
                    text = ''.join(shape.itertext())
                    named = shape.find('p:nvSpPr/p:cNvPr', ns)
                    if named is not None:
                        for role in ('title', 'subtitle'):
                            if text.replace('\n', '') == slide.get(role, '').replace('\n', '') and text:
                                named.set('name', role.title())
                        if text == slide.get('date'):
                            named.set('name', 'Date')
                            for props in shape.findall('.//a:rPr', ns):
                                props.set('i', '1')
            if name.startswith('ppt/notesSlides/notesSlide'):
                number = int(Path(name).stem.removeprefix('notesSlide'))
                for shape in element.findall('.//p:sp', ns):
                    ph = shape.find('p:nvSpPr/p:nvPr/p:ph', ns)
                    if ph is None or ph.get('type') != 'body':
                        continue
                    body = shape.find('p:txBody', ns)
                    for paragraph in body.findall('a:p', ns):
                        body.remove(paragraph)
                    for line in spec['slides'][number - 1]['notes'].split('\n'):
                        if not line:
                            ET.SubElement(body, '{'+ns['a']+'}p')
                        else:
                            body.append(note_paragraph(
                                line, bold=line in ('Notes', 'Sources'), bullet=line not in ('Notes', 'Sources')))
            data = xml(element)
        output.writestr(name, data)
print('Prepared native chart workbook, heading roles and speaker notes')
