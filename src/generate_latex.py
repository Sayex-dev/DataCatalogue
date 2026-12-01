#!/usr/bin/env python3
"""
LaTeX Generator - Produces .tex file from structured artifact data.
"""

import json
import os
import re
import sys

# Characters that pdflatex cannot typeset with the current font setup.
# Values are LaTeX replacements; None means "keep as is".
UNICODE_REPLACEMENTS = {
    '\u221e': r'\(\infty\)',      # ∞
    '\u2013': '--',               # –
    '\u2014': '---',              # —
    '\u201e': '"',                # „
    '\u201c': '"',                # "
    '\u201d': '"',                # "
    '\u2019': "'",                # ’
    '\u2026': '...',              # …
    '\u0161': r'\v{s}',           # š
    '\u00d7': r'\(\times\)',      # ×
    '\u00b7': r'\textperiodcentered{}',  # ·
    '\u2032': r"$'$",             # ′
    '\u2033': r"$''$",            # ″
    '\u2264': r'\(\leq\)',        # ≤
    '\u2265': r'\(\geq\)',        # ≥
    '\u00a0': '~',                # non-breaking space
    '\u00a9': r'\textcopyright{}',  # ©
}

# Characters the T1/tgtermes font set can render directly.
SAFE_UNICODE = set('äöüÄÖÜßéèàâêîôûçñáíóú')

# Filled while generating; reported at the end of the run.
UNKNOWN_UNICODE = {}


def sanitize_unicode(text):
    """Replace characters pdflatex cannot handle and track unknown ones."""
    if not text:
        return ''
    out = []
    for ch in text:
        if ord(ch) < 128 or ch in SAFE_UNICODE:
            out.append(ch)
        elif ch in UNICODE_REPLACEMENTS:
            out.append(UNICODE_REPLACEMENTS[ch])
        else:
            UNKNOWN_UNICODE[ch] = UNKNOWN_UNICODE.get(ch, 0) + 1
            out.append(ch)
    return ''.join(out)


def latex_escape(text):
    """Escape text for LaTeX body text. Unicode is normalized afterwards."""
    if not text:
        return ''

    escape_map = {
        '&': r'\&', '%': r'\%', '#': r'\#', '_': r'\_',
        '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\^{}',
    }
    result = []
    i = 0
    while i < len(text):
        if text[i] == '\\' and i + 1 < len(text) and text[i + 1].isalpha():
            # Keep existing LaTeX commands intact
            result.append(text[i])
            i += 1
            while i < len(text) and text[i].isalpha():
                result.append(text[i])
                i += 1
            continue
        elif text[i] in escape_map:
            result.append(escape_map[text[i]])
        else:
            result.append(text[i])
        i += 1

    return sanitize_unicode(''.join(result))


def escape_meta(text):
    """Escape text for metadata fields. Newlines become line breaks."""
    if not text:
        return ''

    text = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    text = r' \\ '.join(lines)

    escape_map = {
        '&': r'\&', '%': r'\%', '#': r'\#', '_': r'\_',
        '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\^{}',
    }
    for char, repl in escape_map.items():
        text = text.replace(char, repl)

    return sanitize_unicode(text)


def format_body_text(text):
    """Blank lines become new paragraphs, single newlines become spaces."""
    if not text:
        return ''
    paragraphs = re.split(r'\n\s*\n', text)
    formatted = []
    for para in paragraphs:
        para = re.sub(r'\s*\n\s*', ' ', para.strip())
        if para:
            formatted.append(para)
    return '\n\n\\par\n\n'.join(formatted)


def find_image_file(img_name, bilder_dir):
    """Find image file, handling naming mismatches like .jpg.jpg."""
    if not img_name:
        return None
    exact = os.path.join(bilder_dir, img_name)
    if os.path.isfile(exact):
        return exact

    # Try matching by base name (strip extensions iteratively)
    base = img_name
    while True:
        base, ext = os.path.splitext(base)
        if not ext:
            break
        for fname in sorted(os.listdir(bilder_dir)):
            if fname.startswith(base) and os.path.isfile(
                    os.path.join(bilder_dir, fname)):
                return os.path.join(bilder_dir, fname)

    return None


def latex_path_escape(path):
    r"""
    Escape a file name for \includegraphics.

    A literal space ends the argument, so it must become '\space'. A control
    space ('\ ') is not usable here: with this preamble it breaks the file
    lookup, and '\space' is expanded correctly by the graphics package.
    """
    out = []
    for ch in path:
        if ch == ' ':
            out.append(r'\space ')
        elif ch in '#%&_{}':
            out.append('\\' + ch)
        else:
            out.append(ch)
    return ''.join(out)


def split_references(value):
    """Split ';'-separated image references into a list."""
    if not value:
        return []
    return [part.strip() for part in value.split(';') if part.strip()]


# Trailing source marker in "Beschreibung extern" -> label of the description
# box. The marker is removed from the text and replaced by the label.
EXTERN_SOURCE_LABELS = {
    'mp': 'Beschreibung MuseumPlus UZH',
    'BM': 'Beschreibung British Museum',
    'Bonhams': 'Beschreibung Bonhams',
    "Christie's": 'Beschreibung Christie\'s',
    'Koller': 'Beschreibung Koller',
    "Sotheby's": 'Beschreibung Sotheby\'s',
}

EXTERN_MARKER_RE = re.compile(r'\s*\(([^()]{1,20})\)\s*$')


def strip_fischer_marker(text):
    """Remove the '(F)' source marker and the spaces around it."""
    return re.sub(r'[ \t]*\(F\)[ \t]*', '', text).strip()


def description_box(artifact):
    """
    Text and label for the highlighted description box.

    The catalogue text from Fischer is preferred. When it is missing, the
    external description is used and its trailing source marker (mp, BM,
    Bonhams, ...) becomes the label.
    """
    fischer = (artifact.get('beschreibung_fischer') or '').strip()
    if fischer:
        return (strip_fischer_marker(fischer),
                'Beschreibung Katalog Galerie Fischer 1936')

    extern = (artifact.get('beschreibung_extern') or '').strip()
    if not extern:
        return '', ''

    match = EXTERN_MARKER_RE.search(extern)
    if match and match.group(1) in EXTERN_SOURCE_LABELS:
        return (strip_fischer_marker(extern[:match.start()].rstrip()),
                EXTERN_SOURCE_LABELS[match.group(1)])

    return strip_fischer_marker(extern), 'Beschreibung extern'


def fmt_date(date_str):
    """Convert a database date to DD.MM.YYYY, resolving ±∞."""
    if not date_str:
        return ''
    s = date_str.strip()
    if s in ('\u221e', '+\u221e'):
        return 'heute'
    if s == '-\u221e':
        return 'unbekannt'
    # Remove trailing .0 on year-only floats (e.g. "1800.0")
    if s.endswith('.0') and s[:-2].replace('.', '', 1).isdigit():
        return s[:-2]
    # YYYY-MM-DD → DD.MM.YYYY
    parts = s.split('-')
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f'{parts[2]}.{parts[1]}.{parts[0]}'
    # YYYY-MM → MM.YYYY
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return f'{parts[1]}.{parts[0]}'
    return s


def format_entry_fields(artifact):
    """
    All metadata and reference fields as one block.

    Labels follow the CSV column names so the catalogue and the export stay
    consistent. Fields without data are omitted.
    """
    def clean(value):
        return escape_meta(value) if value else ''

    rows = [
        # Steckbrief
        ('Standort', clean(artifact.get('aktueller_standort'))),
        ('Eigentümer', clean(artifact.get('eigentuemer'))),
        ('Status', clean(artifact.get('status'))),
        ('Material', clean(artifact.get('material'))),
        ('Grösse', clean(artifact.get('groesse'))),
        ('Datierung', clean(artifact.get('datierung'))),
        ('Kulturkreis', clean(artifact.get('kulturkreis'))),
        ('Infos Fundort', clean(artifact.get('weitere_info_fundort'))),
        ('Künstler', clean(artifact.get('kuenstler'))),
        ('Erhaltung', clean(artifact.get('erhaltung'))),
        ('Auktion 1936, Lot-Nr.', clean(artifact.get('katalog_fischer'))),
        ('Inv. Nr. UZH', clean(artifact.get('inv_nr_uzh'))),
        ('Platzierung im Haus', clean(artifact.get('platzierung_haus'))),
        # References
        ('Literatur', clean(artifact.get('referenz_literatur'))),
        ('in Kunsthandel', clean(artifact.get('auktionen'))),
        ('Vergleiche', clean(artifact.get('vergleiche'))),
        ('Provenienz', clean(artifact.get('provenienz'))),
    ]
    return [(label, value) for label, value in rows if value]


# Fields whose value is a list of measurements (H/B/T). When the value spans
# several lines the label gets its own line so the values align under each
# other; a single measurement stays inline with the label.
STACKED_FIELDS = {'Grösse'}


# Vertical space kept free before the location table: heading, column header
# and the first row (which wraps to several lines in the Ort column). A
# longtable only keeps its own head with the first row, so without this
# reservation the heading can be left alone at the bottom of a page while the
# table starts on the next one.
LOCATION_TABLE_RESERVE = '4cm'


def format_location_table(artifact, reserve_space=False):
    """
    Chronological location history as a fixed-width longtable.

    A longtable breaks across pages, so a very detailed object (one has 30+
    provenance rows) no longer loses every row below the page bottom.

    reserve_space is set for entries emitted breakably: the heading is then
    preceded by a page break check, so it cannot be orphaned above the table.
    """
    locations = artifact.get('all_locations', [])
    if not locations:
        return ''

    rows_data = []
    has_ort = False
    for loc in locations:
        # For the Fundort the label already is the place name.
        ort = '' if loc.get('is_fundort') else escape_meta(loc.get('ort', ''))
        if ort:
            has_ort = True
        rows_data.append({
            'label': escape_meta(loc.get('label', '')),
            'ort': ort,
            'start': fmt_date(loc.get('date_start', '')),
            'end': fmt_date(loc.get('date_end', '')),
            'sammler': escape_meta(loc.get('sammler', '')),
            'is_fundort': bool(loc.get('is_fundort')),
        })

    if not rows_data:
        return ''

    rows = []
    for item in rows_data:
        if not item['start'] and not item['end']:
            date_cells = r'\multicolumn{2}{@{}l}{unbekannt}'
        else:
            date_cells = f"{item['start']} & {item['end']}"
        sammler = item['sammler'] if (item['sammler'] and not item['is_fundort']) else ''

        row = f"{item['label']} & {date_cells}"
        if has_ort:
            row += ' & ' + (item['ort'] or '')
        row += ' & ' + (sammler or '')
        row += r' \\'
        rows.append(row)

    # Column widths add up to <= 16cm (A4 minus 2 x 2.5cm margins).
    if has_ort:
        spec = (r'@{}>{\raggedright\arraybackslash}p{3.9cm}'
                r'@{\hspace{6pt}}>{\raggedright\arraybackslash}p{2.0cm}'
                r'@{\hspace{6pt}}>{\raggedright\arraybackslash}p{2.0cm}'
                r'@{\hspace{6pt}}>{\raggedright\arraybackslash}p{2.6cm}'
                r'@{\hspace{6pt}}>{\raggedright\arraybackslash}p{2.9cm}@{}')
        header = (r'\tablehead{Sammlung} & \tablehead{von} & \tablehead{bis} '
                  r'& \tablehead{Ort} & \tablehead{Sammler} \\')
    else:
        spec = (r'@{}>{\raggedright\arraybackslash}p{5.0cm}'
                r'@{\hspace{6pt}}>{\raggedright\arraybackslash}p{2.5cm}'
                r'@{\hspace{6pt}}>{\raggedright\arraybackslash}p{2.5cm}'
                r'@{\hspace{6pt}}>{\raggedright\arraybackslash}p{4.0cm}@{}')
        header = (r'\tablehead{Sammlung} & \tablehead{von} & \tablehead{bis} '
                  r'& \tablehead{Sammler} \\')

    # A long provenance history (one object can have 30+ rows) must be able to
    # break across pages, otherwise every row below the page bottom is lost.
    # The column header is repeated after a break.
    lines = []
    if reserve_space:
        # Break before the heading when the table would not fit below it.
        # \catalogbreak is a no-op on a fresh page, so no blank page appears.
        lines.append(r'\catalogbreak{' + LOCATION_TABLE_RESERVE + '}')
    lines.extend([
        r'\vspace{6pt}',
        r'\noindent{\sffamily\fontsize{12pt}{14.5pt}\selectfont\bfseries'
        r'\color{metagray}Standortverlauf\par}',
        r'\vspace{6pt}',
        r'\rowcolors{2}{zebra}{white}',
        r'{\sffamily\fontsize{11pt}{13.5pt}\selectfont\color{metagray}',
        # The heading must not be separated from the table it introduces.
        r'\nobreak',
        r'\begin{longtable}{' + spec + '}',
        r'\rowcolor{white}',
        header,
        r'\midrule',
        r'\endfirsthead',
        r'\rowcolor{white}',
        header,
        r'\midrule',
        r'\endhead',
    ])
    lines.extend(rows)
    lines.extend([
        r'\bottomrule',
        r'\end{longtable}',
        r'}',
    ])
    return '\n'.join(lines)


def image_entries(artifact, bilder_dir):
    """
    One entry per image declared in Bildreferenz and Bild, in export order.

    Returns dicts with index, declared name, found path (or None), caption
    and Abbildungsnachweis.
    """
    captions = split_references(artifact.get('bildbeschreibung'))
    proofs = split_references(artifact.get('abbildungsnachweis'))

    entries = []
    for index, name in enumerate(artifact.get('images', [])):
        entries.append({
            'index': index,
            'name': name,
            'path': find_image_file(name, bilder_dir),
            'caption': captions[index] if index < len(captions) else '',
            'proof': proofs[index] if index < len(proofs) else '',
        })
    return entries


def placeholder_box(label):
    """Quiet dashed box shown when a figure file is missing."""
    esc = (label.replace('_', r'\_').replace('&', r'\&')
           .replace('%', r'\%').replace('#', r'\#'))
    content = r'\centering\color{refgray}Bild nicht verfügbar'
    if esc:
        # Long file names must be allowed to break at any character.
        content += (r'\\[2pt]{\fontsize{8pt}{10pt}\selectfont\ttfamily '
                    + r'\allowbreak{}'.join(esc) + '}')
    return (
        r'{\fontsize{10pt}{13pt}\selectfont'
        r'\setlength{\fboxrule}{0.4pt}\setlength{\fboxsep}{6pt}'
        r'\fcolorbox{quoteborder}{quotebg}{'
        r'\parbox{\dimexpr\linewidth-2\fboxsep-2\fboxrule\relax}{'
        + content + r'}}\par}'
    )


def format_image_block(artifact, bilder_dir, publish=False,
                       keep_together=True):
    """
    Figures with their caption directly below the image.

    Returns the LaTeX block and the number of figures actually rendered.
    In publish mode figures whose file is missing are omitted entirely.

    keep_together wraps every figure in 'samepage' so an image is never
    separated from its caption. That is only safe in the paged composition,
    where the whole entry is one unbreakable box anyway. In the breakable
    'paracol' composition an unbreakable group that does not fit the
    remaining space makes paracol defer the entire column to the next page,
    which left the first page of long entries without any figure at all.
    """
    lines = []
    entries = image_entries(artifact, bilder_dir)

    if not entries:
        # No Bildreferenz/Bild in the export: no image, no placeholder.
        return '', 0

    rendered = 0
    for entry in entries:
        if not entry['path'] and publish:
            # A published catalogue omits missing figures instead of showing
            # the "Bild nicht verfügbar" placeholder.
            continue

        rendered += 1
        number = rendered
        if keep_together:
            lines.append(r'\begin{samepage}')
        lines.append(r'\begin{center}')

        if entry['path']:
            image_path = latex_path_escape(
                '../bilder/' + os.path.basename(entry['path']))
            lines.append(
                r'\includegraphics[width=\linewidth,height=0.32\textheight,'
                f'keepaspectratio]{{{image_path}}}'
            )
        else:
            lines.append(placeholder_box(entry['name']))

        # \includegraphics does not end a paragraph, so without this the
        # caption and the Abbildungsnachweis would start beside the image.
        lines.append(r'\par')

        if entry['caption']:
            lines.append(r'\vspace{4pt}')
            lines.append(
                r'{\fontsize{11pt}{13.5pt}\selectfont\itshape '
                + escape_meta(f'Abb. {number}: {entry["caption"]}') + r'\par}'
            )
        if entry['proof']:
            lines.append(f'\\imageproof{{{escape_meta(entry["proof"])}}}')

        lines.append(r'\end{center}')
        if keep_together:
            lines.append(r'\end{samepage}')
        lines.append(r'\vspace{10pt}')

    return '\n'.join(lines), rendered



# Per-artifact layout overrides from catalog_config.json. Artifacts that are
# not listed keep the automatic rule, so only the objects that need a
# different composition have to be maintained.
DESCRIPTION_LAYOUTS = ('auto', 'full_width', 'column')


def artifact_config_key(artifact):
    """
    Config key of an artifact: its catalogue number, e.g. "28" or "11b".

    The number is what the printed catalogue shows, so it is the natural key
    for hand-maintained overrides. It is only unique per chapter, so the
    chapter (Gattung) can be prefixed: "Bronze-28". Objects without a number
    fall back to their object_id.
    """
    number = artifact.get('kat_nummer')
    if number is None:
        return str(artifact.get('object_id') or '')
    return f"{number}{artifact.get('kat_suffix') or ''}"


def artifact_config_keys(artifact):
    """All keys an override may use, most specific first."""
    number = artifact_config_key(artifact)
    keys = []
    gattung = (artifact.get('gattung') or '').strip()
    if gattung and number:
        keys.append(f'{gattung}-{number}')
    if number:
        keys.append(number)
    object_id = str(artifact.get('object_id') or '')
    if object_id:
        keys.append(object_id)
    return keys


def load_config(path):
    """
    Read the per-artifact overrides.

    A missing file is not an error: without it every artifact uses the
    automatic layout. Returns {key: {'description_layout': value}}.
    """
    if not path or not os.path.isfile(path):
        return {}

    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise SystemExit(
            f'[latex_generator] ERROR: cannot read {path}: {exc}')

    artifacts = data.get('artifacts') or {}
    if not isinstance(artifacts, dict):
        raise SystemExit(
            f'[latex_generator] ERROR: {path}: "artifacts" must be an object '
            'keyed by catalogue number (e.g. "28", "Bronze-28") or object_id')

    overrides = {}
    for key, entry in artifacts.items():
        if not isinstance(entry, dict):
            print(f'[latex_generator] WARNING: {path}: entry "{key}" is not an '
                  'object, ignored')
            continue
        layout = str(entry.get('description_layout', 'auto')).strip().lower()
        if layout not in DESCRIPTION_LAYOUTS:
            print(f'[latex_generator] WARNING: {path}: "{key}" has unknown '
                  f'description_layout "{layout}", using "auto"')
            layout = 'auto'
        overrides[str(key).strip()] = {'description_layout': layout}
    return overrides


def resolve_description_layout(artifact, overrides, used=None):
    """
    Layout override for one artifact: 'auto', 'full_width' or 'column'.

    Keys are tried most specific first: "Bronze-28", then "28", then the
    object_id. Unlisted artifacts stay 'auto'.
    """
    for key in artifact_config_keys(artifact):
        if key in overrides:
            if used is not None:
                used[key] = used.get(key, 0) + 1
            return overrides[key]['description_layout']
    return 'auto'


def _description_content(artifact, box_text, box_label, box_env):
    """
    Description block: the catalogue box plus the external description.

    box_env selects the tcolorbox variant. A breakable box must not be nested
    in an unbreakable one (minipage, paracol column, \\vbox): it cannot break
    there, so tcolorbox emits one fragment per line instead, which loses the
    label colour and overlaps the text. Callers pass 'quotebox' inside a
    minipage and 'quoteboxbreak' at the top level of the page.
    """
    content = []
    if box_text:
        content.append(f'\\begin{{{box_env}}}')
        content.append(
            r'{\fontsize{9pt}{11.5pt}\selectfont\bfseries\color{accent}'
            + escape_meta(box_label) + r':\par}'
        )
        content.append(r'\vspace{4pt}')
        content.append(latex_escape(format_body_text(box_text)))
        content.append(f'\\end{{{box_env}}}')
        content.append('')

    if artifact.get('beschreibung_mie'):
        content.append(
            latex_escape(format_body_text(artifact['beschreibung_mie']))
        )
        content.append('')
    return content


def generate_artifact_entry(artifact, bilder_dir, chapter='',
                           first_in_chapter=False, label='', publish=False,
                           description_layout='auto'):
    """
    Generate LaTeX for one artifact.

    The entry is measured first and only moved to the next page when it would
    otherwise be split; entries taller than a page are allowed to break.
    """
    kn = artifact['katalognummer']
    artifact_name = escape_meta(artifact['name'])
    obergattung = escape_meta(artifact.get('obergattung', ''))
    chapter_mark = escape_meta(chapter)

    # Body of the entry, kept as a unit so its height can be measured.
    body = []
    body.append(f'\\artifacttitle{{{kn}}}{{{artifact_name}}}')
    body.append(r'\vspace{6pt}')

    # Metadata block
    meta_content = [r'{\parskip=0pt\relax']
    fields = format_entry_fields(artifact)
    if fields:
        meta_content.append(r'\metablock{')
        meta_content.extend(
            f'\\metaitemstack{{{label}}}{{{value}}}'
            if label in STACKED_FIELDS and r' \\ ' in value
            else f'\\metaitem{{{label}}}{{{value}}}'
            for label, value in fields
        )
        meta_content.append('}')
    meta_content.append(r'}')

    # Description box: catalogue text from Fischer, or the external
    # description with its source marker turned into the label.
    box_text, box_label = description_box(artifact)
    desc_content = _description_content(artifact, box_text, box_label,
                                        'quotebox')

    # Two variants of the same figures: the paged composition keeps each
    # figure with its caption, the breakable one must not, or paracol defers
    # the whole figure column to the next page (see format_image_block).
    image_block, image_count = format_image_block(artifact, bilder_dir, publish)
    flow_image_block, _ = format_image_block(artifact, bilder_dir, publish,
                                             keep_together=False)

    # A long description next to a single figure would be squeezed into the
    # narrow text column, so it moves below the two-column block and uses the
    # full width instead. catalog_config.json can force either composition
    # per artifact; 'auto' keeps the rule below.
    if description_layout == 'full_width':
        wide_description = bool(desc_content)
    elif description_layout == 'column':
        wide_description = False
    else:
        wide_description = (bool(box_text) and len(box_text) > 200
                            and image_count == 1)

    # The paged composition puts the description inside a minipage, so it must
    # use the unbreakable box variant there.
    body.extend(_paged_layout(meta_content, desc_content, image_block,
                             wide_description))

    table = format_location_table(artifact)
    if table:
        body.append('')
        body.append(table)

    lines = []
    lines.append('')
    lines.append(r'\FloatBarrier')
    lines.append('')
    lines.append('%' + '-' * 60)
    lines.append(f'% Katalog-Nr. {kn}: {artifact["name"][:60]}')
    lines.append('%' + '-' * 60)
    lines.append('')

    # The label goes inside the measured box: a \write is only executed when
    # the box is contributed to a page, so \pageref points at the page the
    # entry actually lands on, even when TeX moves it to the next page.
    if label:
        body.insert(0, f'\\label{{art:{label}}}')

    gap_lines = [] if first_in_chapter else [r'\vspace{16pt}']

    # Content of the breakable variant: the same title, metadata and figures in
    # the same two columns (paracol instead of minipages), so a long entry
    # keeps its layout and still continues on the next page.
    #
    # The title is boxed for the same reason as in the paged variant: emitted
    # bare at the top of a page, the paragraph start glue above it belongs to
    # the page and is discarded, so the title moves up onto the header rule.
    # Inside a box the lead is kept, and the title starts at the same height on
    # both paths.
    flow_title = (f'\\label{{art:{label}}}' if label else '')
    flow_title += f'\\artifacttitle{{{kn}}}{{{artifact_name}}}'
    flow_body = [r'\vbox{' + flow_title + '}']
    # Inside a paracol column the description is boxed again, so it needs the
    # unbreakable variant; only the wide composition emits it at the top level
    # of the page, where it may break.
    flow_desc_content = _description_content(artifact, box_text, box_label,
                                             'quotebox')
    flow_wide_desc_content = _description_content(artifact, box_text,
                                                  box_label, 'quoteboxbreak')
    flow_body.append(
        '\n'.join(_flow_layout(meta_content, flow_desc_content,
                               flow_image_block, wide_description,
                               flow_wide_desc_content))
    )
    if table:
        flow_body.append('')
        # Emitted breakably, the table can start at the bottom of a page and
        # leave its heading behind. Reserve the space for heading and header.
        flow_body.append(format_location_table(artifact, reserve_space=True))

    # Entries are kept as a whole unit on one page when they fit. An entry
    # taller than the page cannot be kept together, and boxing it would only
    # push its content below the bottom margin, where it is lost silently.
    # It is then emitted breakably: TeX splits it between lines and continues
    # on the next page.
    # \count0 is TeX's page counter (\c@page) and must never be used as a
    # scratch register; \count255 is private to this generator.
    lines.append(r'\begingroup')
    lines.append(r'\setbox0=\vbox{%')
    lines.extend(body)
    lines.append(r'}')
    lines.append(
        r'\ifdim\dimexpr\ht0+\dp0' + ('' if first_in_chapter else '+16pt')
        + r'\relax<\textheight'
    )
    lines.append(r'  \count255=0 % fits: keep the entry together')
    lines.append(r'\else')
    lines.append(r'  \count255=1 % taller than a page: must break')
    lines.append(r'\fi')

    # Start a new page when the entry does not fit the remaining space. This
    # also covers entries taller than a page: they are emitted breakably
    # below, but they must not start at the bottom of a page, where only the
    # title would fit and the body would continue on the next page without it.
    # \pagegoal is \maxdimen on a fresh page, so a page that is already empty
    # is never cleared again (which would leave a blank page behind).
    if not first_in_chapter:
        lines.append(r'\ifdim\pagegoal<\maxdimen\relax')
        lines.append(
            r'  \ifdim\dimexpr\ht0+\dp0+16pt\relax'
            r'>\dimexpr\pagegoal-\pagetotal+1pt\relax')
        lines.append(r'    \clearpage')
        lines.append(r'  \fi')
        lines.append(r'\fi')

    # The marks are set after the page break: emitted before it, they would
    # describe the page the entry was pushed away from.
    lines.append(r'\markboth{' + chapter_mark + '}{' + (obergattung or '') + '}')
    lines.extend(gap_lines)

    # parfillskip is non-zero here because of KOMA's parskip=half, which would
    # make a box paragraph 10.95pt too wide.
    lines.append(r'\ifnum\count255=0\relax')
    lines.append(r'  \vbox{\box0}%')
    lines.append(r'\else')
    # The label is part of the flow title box above, so it is not repeated.
    lines.extend(flow_body)
    lines.append(r'\fi')
    lines.append(r'\endgroup')
    lines.append('')
    return '\n'.join(lines)



def _paged_layout(meta_content, desc_content, image_block, wide_description):
    """Two-column composition used when the whole entry fits on a page."""
    lines = []
    if image_block and wide_description:
        lines.extend([
            r'\noindent',
            r'\begin{minipage}[t]{0.55\textwidth}',
            '\n'.join(meta_content),
            r'\end{minipage}',
            r'\hfill',
            r'\begin{minipage}[t]{0.42\textwidth}',
            r'\vspace{0pt}',
            image_block,
            r'\end{minipage}',
            '',
            r'\vspace{6pt}',
            r'\noindent',
            # Same width as the two columns above (0.55 + 0.42).
            r'\begin{minipage}[t]{0.97\textwidth}',
            '\n'.join(desc_content),
            r'\end{minipage}',
        ])
    elif image_block:
        # Two columns: text left, figure right.
        lines.extend([
            r'\noindent',
            r'\begin{minipage}[t]{0.55\textwidth}',
            '\n'.join(meta_content + desc_content),
            r'\end{minipage}',
            r'\hfill',
            r'\begin{minipage}[t]{0.42\textwidth}',
            r'\vspace{0pt}',
            image_block,
            r'\end{minipage}',
        ])
    else:
        # No figure: the text uses the full width instead of leaving the right
        # column empty (90% of the objects have no image).
        lines.extend([
            r'\noindent',
            r'\begin{minipage}[t]{0.78\textwidth}',
            '\n'.join(meta_content + desc_content),
            r'\end{minipage}',
        ])
    return lines



def _flow_layout(meta_content, desc_content, image_block, wide_description,
                 wide_desc_content=None):
    """
    Breakable composition of the same content, for entries taller than a page.

    Mirrors _paged_layout exactly: text and figures side by side in the same
    widths, but built with 'paracol' so both columns continue on the next page
    instead of forming one unbreakable box. An entry without a figure uses the
    full text width here too, otherwise long words and URLs would overflow the
    narrow column.

    wide_desc_content is the description for the wide composition, which is
    emitted outside paracol and may therefore use the breakable box variant.
    """
    if not image_block:
        # No paracol here either, so the description is emitted at the top
        # level of the page and may use the breakable box variant.
        return (list(meta_content)
                + list(wide_desc_content
                       if wide_desc_content is not None else desc_content))

    lines = [
        # paracol only reads these when it starts the environment; issued
        # inside it the widths are ignored and every column keeps an equal
        # share of the text width.
        r'\setlength{\columnsep}{0.03\textwidth}',
        r'\setcolumnwidth{0.55\textwidth,0.42\textwidth}',
        r'\begin{paracol}{2}',
    ]
    if wide_description:
        # Long description goes below the two columns at full width.
        lines.append(r'\noindent')
        lines.extend(meta_content)
        lines.append(r'\switchcolumn')
        lines.append(image_block)
        lines.append(r'\end{paracol}')
        lines.append(r'\vspace{6pt}')
        lines.append(r'\noindent')
        lines.extend(wide_desc_content
                     if wide_desc_content is not None else desc_content)
        return lines

    lines.append(r'\noindent')
    lines.extend(meta_content)
    lines.extend(desc_content)
    lines.append(r'\switchcolumn')
    lines.append(image_block)
    lines.append(r'\end{paracol}')
    return lines

    # Measure the entry and start a new page only when it would be split. The
    # first entry of a chapter always stays on its chapter page; entries taller
    # than a page are allowed to break.
    lines.append(r'\begingroup')
    lines.append(r'\setbox0=\vbox{%')
    lines.extend(body)
    lines.append(r'}')

    # The gap before the entry counts against the page: a box that fits
    # \textheight but not \textheight minus the gap would be pushed onto the
    # next page and leave a blank one behind. The depth counts too: \vbox{\box0}
    # occupies \ht0 + \dp0, and a box whose height alone fits but whose total
    # does not is still pushed onto the next page.
    gap = '0pt' if first_in_chapter else '16pt'
    entry_height = r'\dimexpr\ht0+\dp0+' + gap + r'\relax'

    # Start a new page when the entry does not fit the remaining space. This
    # also covers entries taller than a page: they are unboxed below and may
    # break, but they must not start at the bottom of a page, where only the
    # title would fit and the body would continue on the next page without it.
    # \pagegoal is \maxdimen on a fresh page, so a page that is already empty
    # is never cleared again (which would leave a blank page behind).
    if not first_in_chapter:
        lines.append(r'\ifdim\pagegoal<\maxdimen\relax')
        lines.append(
            r'  \ifdim' + entry_height +
            r'>\dimexpr\pagegoal-\pagetotal+1pt\relax')
        lines.append(r'    \clearpage')
        lines.append(r'  \fi')
        lines.append(r'\fi')

    # The marks are set after the page break: emitted before it, they would
    # describe the page the entry was pushed away from.
    lines.append(r'\markboth{' + chapter_mark + '}{' + (obergattung or '') + '}')

    # The vertical gap belongs after the page break: emitted before it, it
    # would be the only content of the page it is pushed onto. The first entry
    # of a chapter already follows the chapter heading, so it needs no gap.
    if not first_in_chapter:
        lines.append(r'\vspace{16pt}')
    # parfillskip is non-zero here because of KOMA's parskip=half, which would
    # make the box paragraph 10.95pt too wide.
    # An entry that does not fit the page together with the gap must be
    # unboxed: an unbreakable \vbox of that height cannot fit on the fresh
    # page and would be pushed onto the next one, leaving a blank page behind.
    lines.append(r'\ifdim' + entry_height + r'<\textheight')
    lines.append(r'  \vbox{\box0}%')
    lines.append(r'\else')
    lines.append(r'  \unvbox0 %')
    lines.append(r'\fi')
    lines.append(r'\endgroup')
    lines.append('')
    return '\n'.join(lines)



def generate_toc_section(data):
    """Generate TOC: chapter per Materialgattung, one row per artifact."""
    toc = data.get('toc', {})
    if not toc:
        return ''

    lines = []
    lines.append('')
    lines.append(r'\begingroup')
    lines.append(r'\setlength{\parindent}{0pt}')
    lines.append(r'\begin{center}')
    lines.append(r'{\fontsize{22pt}{28pt}\selectfont\bfseries '
                 r'\color{accent}Inhaltsverzeichnis}')
    lines.append(r'\par\vspace{4pt}')
    lines.append(r'{\color{accent}\rule{0.6\textwidth}{0.6pt}}')
    lines.append(r'\end{center}')
    lines.append(r'\vspace{18pt}')

    for chapter, artifacts in toc.items():
        heading = escape_meta(chapter)
        lines.append('')
        lines.append(r'\vspace{10pt}')
        lines.append(
            f'{{\\fontsize{{13pt}}{{16pt}}\\selectfont\\bfseries'
            f'\\color{{accent}}{heading}\\par}}'
        )
        lines.append(r'\vspace{1pt}')
        lines.append(r'{\parfillskip=0pt\relax'
                     r'\noindent{\color{quoteborder}\rule{0.35\textwidth}{0.4pt}}\par}')
        lines.append(r'\vspace{5pt}')
        for a in artifacts:
            kn = a['katalognummer']
            nm = escape_meta(a['name'])
            lbl = f"art:{a['katalog_id'].replace('.', '-').replace(' ', '-')}"
            lines.append(
                r'\noindent{\fontsize{10pt}{12.5pt}\selectfont'
                r'\hspace*{1.2em}'
                f'\\textcolor{{accent}}{{{kn}}}\\hspace{{0.6em}}{nm}'
                r'\dotfill\ '
                f'\\pageref{{{lbl}}}'
                r'\par}'
            )
            lines.append(r'\vspace{2.5pt}')
        lines.append(r'\vspace{2pt}')

    lines.append(r'\vspace{16pt}')
    lines.append(r'\endgroup')
    lines.append(r'\newpage')
    return '\n'.join(lines)


def generate_latex(data_path, output_path, bilder_dir, publish=False,
                   config_path=None):
    """Generate complete LaTeX document."""
    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    artifacts = data.get('artifacts', [])
    print(f'[latex_generator] {len(artifacts)} artifacts')

    overrides = load_config(config_path)
    if overrides:
        print(f'[latex_generator] {len(overrides)} layout override(s) from '
              f'{config_path}')
    used_overrides = {}

    # One \rhead per Gattung group: the first artifact of each group sets it.
    doc = [r'\input{catalog_styling.tex}', '', r'\begin{document}', '']

    # Title page: title block in the middle.
    doc.append(r'\thispagestyle{empty}')
    doc.append(r'\begin{center}')
    doc.append(r'\vspace*{\fill}')
    doc.append(r'{\color{accent}\rule{0.18\textwidth}{1.2pt}\par}')
    doc.append(r'\vspace{14pt}')
    doc.append(r'{\fontsize{40pt}{46pt}\selectfont\bfseries Katalog\par}')
    doc.append(r'\vspace{10pt}')
    doc.append(r'{\fontsize{13pt}{17pt}\selectfont\itshape'
               r'\color{metagray}Sammlung Arnold Ruesch\par}')
    doc.append(r'\vspace{14pt}')
    doc.append(r'{\color{accent}\rule{0.18\textwidth}{1.2pt}\par}')
    doc.append(r'\vspace*{\fill}')
    doc.append(r'\end{center}')
    doc.append(r'\newpage')
    doc.append('')

    # TOC
    doc.append(r'\pagestyle{empty}')
    doc.append(r'\setcounter{page}{0}')
    doc.append(generate_toc_section(data))
    doc.append('')

    # Catalog
    doc.append(r'\pagestyle{fancy}')
    doc.append(r'\setcounter{page}{1}')
    doc.append('')

    # Each chapter (Materialgattung) starts on a new page; artifacts flow
    # within the chapter so short entries do not waste a page.
    current_chapter = None
    first_in_chapter = False
    chapters = [a.get('gattung') or 'Ohne Materialgattung' for a in artifacts]
    for index, art in enumerate(artifacts):
        chapter = chapters[index]
        if chapter != current_chapter:
            current_chapter = chapter
            first_in_chapter = True
            doc.append(r'\newpage')
            doc.append(r'\FloatBarrier')
            # No \markboth here: the first entry sets both marks, and an empty
            # right mark would win over it (\rightmark uses the first mark on
            # the page), leaving the Obergattung blank on chapter pages.
            doc.append('')

        label = art['katalog_id'].replace('.', '-').replace(' ', '-')
        doc.append(generate_artifact_entry(
            art, bilder_dir, chapter, first_in_chapter, label, publish,
            resolve_description_layout(art, overrides, used_overrides)))
        first_in_chapter = False
        doc.append('')

    doc.append(r'\end{document}')

    content = '\n'.join(doc)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(content)

    print(f'[latex_generator] Written: {output_path} ({len(content)} chars)')

    # A key that matched nothing is almost always a typo or a stale entry.
    for key in sorted(set(overrides) - set(used_overrides)):
        print(f'[latex_generator] WARNING: layout override "{key}" in '
              f'{config_path} matched no artifact')
    # A bare number is only unique per chapter, so it can hit several objects.
    for key, count in sorted(used_overrides.items()):
        if count > 1:
            print(f'[latex_generator] WARNING: layout override "{key}" in '
                  f'{config_path} applied to {count} artifacts; prefix it with '
                  'the chapter (e.g. "Bronze-28") to target one object')

    if UNKNOWN_UNICODE:
        print('[latex_generator] WARNING: characters without LaTeX mapping:')
        for ch, count in sorted(UNKNOWN_UNICODE.items()):
            print(f'[latex_generator]   U+{ord(ch):04X} {ch!r} x{count}')
    return UNKNOWN_UNICODE


def env_flag(name, default=False):
    """Read a boolean flag from the environment (1/true/yes/on)."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


if __name__ == '__main__':
    dp = sys.argv[1] if len(sys.argv) > 1 else 'artifacts_data.json'
    op = sys.argv[2] if len(sys.argv) > 2 else 'latex_temp/catalog.tex'
    bd = sys.argv[3] if len(sys.argv) > 3 else 'bilder'
    if len(sys.argv) > 4:
        publish = sys.argv[4].strip().lower() in ('1', 'true', 'yes', 'on')
    else:
        publish = env_flag('PUBLISH')
    cp = sys.argv[5] if len(sys.argv) > 5 else 'catalog_config.json'
    generate_latex(dp, op, bd, publish, cp)
