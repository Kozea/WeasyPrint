"""Test PDF-related code, including metadata, bookmarks and hyperlinks."""

import hashlib
import io
import re
from codecs import BOM_UTF16_BE

import pytest

from weasyprint import Attachment
from weasyprint.document import Document, DocumentMetadata
from weasyprint.text.fonts import FontConfiguration
from weasyprint.urls import path2url

from .testing_utils import BASE_URL, FakeHTML, assert_no_logs, capture_logs

# Top and right positions in points, rounded to the default float precision of
# 6 digits, a rendered by pydyf
TOP = round(297 * 72 / 25.4, 6)
RIGHT = round(210 * 72 / 25.4, 6)


@assert_no_logs
@pytest.mark.parametrize('zoom', [1, 1.5, 0.5])
def test_page_size_zoom(zoom):
    pdf = FakeHTML(string='<style>@page{size:3in 4in').write_pdf(zoom=zoom)
    width, height = int(216 * zoom), int(288 * zoom)
    assert f'/MediaBox [0 0 {width} {height}]'.encode() in pdf


@assert_no_logs
def test_bookmarks_1():
    pdf = FakeHTML(string='''
      <h1>a</h1>  #
      <h4>b</h4>  ####
      <h3>c</h3>  ###
      <h2>d</h2>  ##
      <h1>e</h1>  #
    ''').write_pdf()
    # a
    # |_ b
    # |_ c
    # L_ d
    # e
    assert re.findall(b'/Count ([0-9-]*)', pdf)[-1] == b'5'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [
        b'a', b'b', b'c', b'd', b'e']


@assert_no_logs
def test_bookmarks_2():
    pdf = FakeHTML(string='<body>').write_pdf()
    assert b'Outlines' not in pdf


@assert_no_logs
def test_bookmarks_3():
    pdf = FakeHTML(string='<h1>a nbsp…</h1>').write_pdf()
    assert re.findall(b'/Title <(\\w*)>', pdf) == [
        b'feff006100a0006e0062007300702026']


@assert_no_logs
def test_bookmarks_4():
    pdf = FakeHTML(string='''
      <style>
        h1, h2, h3, span { height: 90pt; margin: 0 0 10pt 0 }
      </style>
      <h1>1</h1>
      <h1>2</h1>
      <h2 style="position: relative; left: 20pt">3</h2>
      <h2>4</h2>
      <h3>5</h3>
      <span style="display: block; page-break-before: always"></span>
      <h2>6</h2>
      <h1>7</h1>
      <h2>8</h2>
      <h3>9</h3>
      <h1>10</h1>
      <h2>11</h2>
    ''').write_pdf()
    # 1
    # 2
    # |_ 3
    # |_ 4
    # |  L_ 5
    # L_ 6
    # 7
    # L_ 8
    #    L_ 9
    # 10
    # L_ 11
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [
        str(i).encode() for i in range(1, 12)]
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    counts.pop(0)  # Page count
    outlines = counts.pop()
    assert outlines == b'11'
    assert counts == [
        b'0', b'4', b'0', b'1', b'0', b'0', b'2', b'1', b'0', b'1', b'0']


@assert_no_logs
def test_bookmarks_5():
    pdf = FakeHTML(string='''
      <h2>1</h2> level 1
      <h4>2</h4> level 2
      <h2>3</h2> level 1
      <h3>4</h3> level 2
      <h4>5</h4> level 3
    ''').write_pdf()
    # 1
    # L_ 2
    # 3
    # L_ 4
    #    L_ 5
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [
        str(i).encode() for i in range(1, 6)]
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    counts.pop(0)  # Page count
    outlines = counts.pop()
    assert outlines == b'5'
    assert counts == [b'1', b'0', b'2', b'1', b'0']


@assert_no_logs
def test_bookmarks_6():
    pdf = FakeHTML(string='''
      <h2>1</h2> h2 level 1
      <h4>2</h4> h4 level 2
      <h3>3</h3> h3 level 2
      <h5>4</h5> h5 level 3
      <h1>5</h1> h1 level 1
      <h2>6</h2> h2 level 2
      <h2>7</h2> h2 level 2
      <h4>8</h4> h4 level 3
      <h1>9</h1> h1 level 1
    ''').write_pdf()
    # 1
    # |_ 2
    # L_ 3
    #    L_ 4
    # 5
    # |_ 6
    # L_ 7
    #    L_ 8
    # 9
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [
        str(i).encode() for i in range(1, 10)]
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    counts.pop(0)  # Page count
    outlines = counts.pop()
    assert outlines == b'9'
    assert counts == [b'3', b'0', b'1', b'0', b'3', b'0', b'1', b'0', b'0']


@assert_no_logs
def test_bookmarks_7():
    # Reference for the next test. zoom=1
    pdf = FakeHTML(string='<h2>a</h2>').write_pdf()

    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'a']
    dest, = re.findall(b'/D \\[(.*)\\]', pdf)
    y = round(float(dest.strip().split()[-2]))

    pdf = FakeHTML(string='<h2>a</h2>').write_pdf(zoom=1.5)
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'a']
    dest, = re.findall(b'/D \\[(.*)\\]', pdf)
    assert round(float(dest.strip().split()[-2])) == 1.5 * y


@assert_no_logs
def test_bookmarks_8():
    pdf = FakeHTML(string='''
      <h1>a</h1>
      <h2>b</h2>
      <h3>c</h3>
      <h2 style="bookmark-state: closed">d</h2>
      <h3>e</h3>
      <h4>f</h4>
      <h1>g</h1>
    ''').write_pdf()
    # a
    # |_ b
    # |  |_ c
    # |_ d (closed)
    # |  |_ e
    # |     |_ f
    # g
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [
        b'a', b'b', b'c', b'd', b'e', b'f', b'g']
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    counts.pop(0)  # Page count
    outlines = counts.pop()
    assert outlines == b'5'
    assert counts == [b'3', b'1', b'0', b'-2', b'1', b'0', b'0']


@assert_no_logs
def test_bookmarks_9():
    pdf = FakeHTML(string='''
      <h1 style="bookmark-label: 'h1 on page ' counter(page)">a</h1>
    ''').write_pdf()
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    outlines = counts.pop()
    assert outlines == b'1'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'h1 on page 1']


@assert_no_logs
def test_bookmarks_10():
    pdf = FakeHTML(string='''
      <style>
      div:before, div:after {
         content: '';
         bookmark-level: 1;
         bookmark-label: 'x';
      }
      </style>
      <div>a</div>
    ''').write_pdf()
    # x
    # x
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    outlines = counts.pop()
    assert outlines == b'2'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'x', b'x']


@assert_no_logs
def test_bookmarks_11():
    pdf = FakeHTML(string='''
      <div style="display:inline; white-space:pre;
       bookmark-level:1; bookmark-label:'a'">
      a
      a
      a
      </div>
      <div style="bookmark-level:1; bookmark-label:'b'">
        <div>b</div>
        <div style="break-before:always">c</div>
      </div>
    ''').write_pdf()
    # a
    # b
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    outlines = counts.pop()
    assert outlines == b'2'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'a', b'b']


@assert_no_logs
def test_bookmarks_12():
    pdf = FakeHTML(string='''
      <div style="bookmark-level:1; bookmark-label:contents">a</div>
    ''').write_pdf()
    # a
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    outlines = counts.pop()
    assert outlines == b'1'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'a']


@assert_no_logs
def test_bookmarks_13():
    pdf = FakeHTML(string='''
      <div style="bookmark-level:1; bookmark-label:contents;
                  text-transform:uppercase">a</div>
    ''').write_pdf()
    # a
    counts = re.findall(b'/Count ([0-9-]*)', pdf)
    outlines = counts.pop()
    assert outlines == b'1'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'a']


@assert_no_logs
def test_bookmarks_14():
    pdf = FakeHTML(string='''
      <h1>a</h1>
      <h1> b c d </h1>
      <h1> e
             f </h1>
      <h1> g <span> h </span> i </h1>
    ''').write_pdf()
    assert re.findall(b'/Count ([0-9-]*)', pdf)[-1] == b'4'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [
        b'a', b'b c d', b'e f', b'g h i']


@assert_no_logs
def test_bookmarks_15():
    # Regression test for #1815.
    pdf = FakeHTML(string='''
      <style>@page { size: 10pt 10pt }</style>
      <h1>a</h1>
    ''').write_pdf()
    assert re.findall(b'/Count ([0-9-]*)', pdf)[-1] == b'1'
    assert re.findall(b'/Title \\(([^/]*)\\)', pdf) == [b'a']
    assert b'/XYZ 0 10 0' in pdf


@assert_no_logs
def test_links_none():
    pdf = FakeHTML(string='<body>').write_pdf()
    assert b'Annots' not in pdf


@assert_no_logs
def test_links_15():
    pdf = FakeHTML(string='''
      <style>
        body { margin: 0; font-size: 10pt; line-height: 2 }
        p { display: block; height: 90pt; margin: 0 0 10pt 0 }
        img { width: 30pt; vertical-align: top }
      </style>
      <p><a href=" https://weasy\nprint.org\t"><img src=pattern.png></a></p>
      <p style="padding: 0 10pt"><a
         href="#lipsum"><img style="border: solid 1pt"
                             src=pattern.png></a></p>
      <p id=hello>Hello, World</p>
      <p id=lipsum>
        <a style="display: block; page-break-before: always; height: 30pt"
           href="#hel%6Co"></a>a
      </p>
    ''', base_url=BASE_URL).write_pdf(pdf_version='1.5')

    uris = re.findall(b'/URI \\((.*)\\)', pdf)
    types = re.findall(b'/S (/\\w*)', pdf)
    subtypes = re.findall(b'/Subtype (/\\w*)', pdf)
    rects = [
        [float(number) for number in match.split()] for match in re.findall(
            b'/Rect \\[([\\d\\.]+ [\\d\\.]+ [\\d\\.]+ [\\d\\.]+)\\]', pdf)]

    # 30pt wide (like the image), 20pt high (like line-height)
    assert uris.pop(0) == b'https://weasyprint.org'
    assert subtypes.pop(0) == b'/Link'
    assert types.pop(0) == b'/URI'
    assert rects.pop(0) == [0, TOP, 30, TOP - 20]

    # The image itself: 30*30pt
    assert uris.pop(0) == b'https://weasyprint.org'
    assert subtypes.pop(0) == b'/Link'
    assert types.pop(0) == b'/URI'
    assert rects.pop(0) == [0, TOP, 30, TOP - 30]

    # 32pt wide (image + 2 * 1pt of border), 20pt high
    assert subtypes.pop(0) == b'/Link'
    assert b'/Dest (lipsum)' in pdf
    link = re.search(
        b'\\(lipsum\\)[^>]*\\[\\d+ 0 R /XYZ ([\\d\\.]+ [\\d\\.]+ [\\d\\.]+)]',
        pdf).group(1)
    assert [float(number) for number in link.split()] == [0, TOP, 0]
    assert rects.pop(0) == [10, TOP - 100, 10 + 32, TOP - 100 - 20]

    # The image itself: 32*32pt
    assert subtypes.pop(0) == b'/Link'
    assert rects.pop(0) == [10, TOP - 100, 10 + 32, TOP - 100 - 32]

    # 100% wide (block), 30pt high
    assert subtypes.pop(0) == b'/Link'
    assert b'/Dest (hello)' in pdf
    link = re.search(
        b'\\(hello\\)[^>]*\\[\\d+ 0 R /XYZ ([\\d\\.]+ [\\d\\.]+ [\\d\\.]+)]',
        pdf).group(1)
    assert [float(number) for number in link.split()] == [0, TOP - 200, 0]
    assert rects.pop(0) == [0, TOP, RIGHT, TOP - 30]


@assert_no_logs
def test_links_17():
    pdf = FakeHTML(string='''
      <style>
        body { margin: 0; font-size: 10pt; line-height: 2 }
        p { display: block; height: 90pt; margin: 0 0 10pt 0 }
        img { width: 30pt; vertical-align: top }
      </style>
      <p><a href=" https://weasy\nprint.org\t"><img src=pattern.png></a></p>
      <p style="padding: 0 10pt"><a
         href="#lipsum"><img style="border: solid 1pt"
                             src=pattern.png></a></p>
      <p id=hello>Hello, World</p>
      <p id=lipsum>
        <a style="display: block; page-break-before: always; height: 30pt"
           href="#hel%6Co"></a>a
      </p>
    ''', base_url=BASE_URL).write_pdf(pdf_version='1.7')

    uris = re.findall(b'/URI \\((.*)\\)', pdf)
    types = re.findall(b'/S (/\\w*)', pdf)
    subtypes = re.findall(b'/Subtype (/\\w*)', pdf)
    rects = [
        [float(number) for number in match.split()] for match in
        re.findall(b'/Rect \\[(' + b' '.join(4 * [b'[\\d\\.]+']) + b')\\]', pdf)]
    quad_points = [
        [float(number) for number in match.split()] for match in
        re.findall(b'/QuadPoints \\[([\\d\\. ]+)\\]', pdf)]

    # 1. 30pt wide (like the image), 20pt high (like line-height)
    # 2. The image itself, 30*30pt
    assert uris.pop(0) == b'https://weasyprint.org'
    assert subtypes.pop(0) == b'/Link'
    assert types.pop(0) == b'/URI'
    assert rects.pop(0) == [0, TOP - 30, 30, TOP]
    assert quad_points.pop(0) == [
        0, TOP - 20, 30, TOP - 20, 30, TOP, 0, TOP,
        0, TOP - 30, 30, TOP - 30, 30, TOP, 0, TOP]

    # 1. 32pt wide (image + 2 * 1pt of border), 20pt high
    # 2. The image itself, 32*32pt
    assert subtypes.pop(0) == b'/Link'
    assert b'/Dest (lipsum)' in pdf
    link = re.search(
        b'\\(lipsum\\)[^>]*\\[\\d+ 0 R /XYZ ([\\d\\.]+ [\\d\\.]+ [\\d\\.]+)]',
        pdf).group(1)
    assert [float(number) for number in link.split()] == [0, TOP, 0]
    assert rects.pop(0) == [10, TOP - 100 - 32, 10 + 32, TOP - 100]
    assert quad_points.pop(0) == [
        10, TOP - 100 - 20, 10 + 32, TOP - 100 - 20, 10 + 32, TOP - 100, 10, TOP - 100,
        10, TOP - 100 - 32, 10 + 32, TOP - 100 - 32, 10 + 32, TOP - 100, 10, TOP - 100]

    # 100% wide (block), 30pt high
    assert subtypes.pop(0) == b'/Link'
    assert b'/Dest (hello)' in pdf
    link = re.search(
        b'\\(hello\\)[^>]*\\[\\d+ 0 R /XYZ ([\\d\\.]+ [\\d\\.]+ [\\d\\.]+)]',
        pdf).group(1)
    assert [float(number) for number in link.split()] == [0, TOP - 200, 0]
    assert rects.pop(0) == [0, TOP - 30, RIGHT, TOP]
    assert quad_points.pop(0) == [0, TOP - 30, RIGHT, TOP - 30, RIGHT, TOP, 0, TOP]


@assert_no_logs
def test_sorted_links():
    # Regression test for #1352.
    pdf = FakeHTML(string='''
      <p id="zzz">zzz</p>
      <p id="aaa">aaa</p>
      <a href="#zzz">z</a>
      <a href="#aaa">a</a>
    ''', base_url=BASE_URL).write_pdf()
    assert b'(zzz) <' in pdf.split(b'(aaa) [')[-1]


@assert_no_logs
def test_relative_links_no_height():
    # 100% wide (block), 0pt high
    pdf = FakeHTML(
        string='<a href="../lipsum" style="display: block"></a>a',
        base_url='https://weasyprint.org/foo/bar/').write_pdf()
    assert b'/S /URI\n/URI (https://weasyprint.org/foo/lipsum)'
    assert f'/Rect [0 {TOP} {RIGHT} {TOP}]'.encode() in pdf


@assert_no_logs
def test_relative_links_missing_base():
    # Relative URI reference without a base URI
    pdf = FakeHTML(
        string='<a href="../lipsum" style="display: block"></a>a',
        base_url=None).write_pdf()
    assert b'/S /URI\n/URI (../lipsum)'
    assert f'/Rect [0 {TOP} {RIGHT} {TOP}]'.encode() in pdf


@assert_no_logs
def test_relative_links_internal():
    # Internal URI reference without a base URI: OK
    pdf = FakeHTML(
        string='<a href="#lipsum" id="lipsum" style="display: block"></a>a',
        base_url=None).write_pdf()
    assert b'/Dest (lipsum)' in pdf
    link = re.search(
        b'\\(lipsum\\)[^>]*\\[\\d+ 0 R /XYZ ([\\d\\.]+ [\\d\\.]+ [\\d\\.]+)]',
        pdf).group(1)
    assert [float(number) for number in link.split()] == [0, TOP, 0]
    rect = re.search(
        b'/Rect \\[([\\d\\.]+ [\\d\\.]+ [\\d\\.]+ [\\d\\.]+)\\]',
        pdf).group(1)
    assert [float(number) for number in rect.split()] == [0, TOP, RIGHT, TOP]


@assert_no_logs
def test_relative_links_anchors():
    pdf = FakeHTML(
        string='<a href="#lipsum" id="lipsum" style="display: block"></a>a',
        base_url=None).write_pdf()
    assert b'/Dest (lipsum)' in pdf
    link = re.search(
        b'\\(lipsum\\)[^>]*\\[\\d+ 0 R /XYZ ([\\d\\.]+ [\\d\\.]+ [\\d\\.]+)]',
        pdf).group(1)
    assert [float(number) for number in link.split()] == [0, TOP, 0]
    rect = re.search(
        b'/Rect \\[([\\d\\.]+ [\\d\\.]+ [\\d\\.]+ [\\d\\.]+)\\]',
        pdf).group(1)
    assert [float(number) for number in rect.split()] == [0, TOP, RIGHT, TOP]


@assert_no_logs
def test_relative_links_different_base():
    pdf = FakeHTML(
        string='<a href="/test/lipsum"></a>a',
        base_url='https://weasyprint.org/foo/bar/').write_pdf()
    assert b'https://weasyprint.org/test/lipsum' in pdf


@assert_no_logs
def test_relative_links_same_base():
    pdf = FakeHTML(
        string='<a id="test" href="/foo/bar/#test"></a>a',
        base_url='https://weasyprint.org/foo/bar/').write_pdf()
    assert b'/Dest (test)' in pdf


@assert_no_logs
def test_missing_links():
    with capture_logs() as logs:
        pdf = FakeHTML(string='''
          <style> a { display: block; height: 15pt } </style>
          <a href="#lipsum"></a>
          <a href="#missing" id="lipsum"></a>
          <a href=""></a>a
        ''', base_url=None).write_pdf(pdf_version='1.5')
    assert b'/Dest (lipsum)' in pdf
    assert len(logs) == 1
    link = re.search(
        b'\\(lipsum\\)[^>]*\\[\\d+ 0 R /XYZ ([\\d\\.]+ [\\d\\.]+ [\\d\\.]+)]',
        pdf).group(1)
    assert [float(number) for number in link.split()] == [0, TOP - 15, 0]
    rect = re.search(
        b'/Rect \\[([\\d\\.]+ [\\d\\.]+ [\\d\\.]+ [\\d\\.]+)\\]',
        pdf).group(1)
    assert [float(number) for number in rect.split()] == [
        0, TOP, RIGHT, TOP - 15]
    assert 'ERROR: No anchor #missing for internal URI reference' in logs[0]


@assert_no_logs
def test_anchor_multiple_pages():
    pdf = FakeHTML(string='''
      <style> a { display: block; break-after: page } </style>
      <div id="lipsum">
        <a href="#lipsum"></a>
        <a href="#lipsum"></a>
        <a href="#lipsum"></a>
      </div>
    ''', base_url=None).write_pdf()
    first_page, = re.findall(b'/Kids \\[(\\d+ 0 R)', pdf)
    assert first_page in re.search(b'/Names \\[\\(lipsum\\) ([^\\]]*)\\]', pdf).group(1)


@assert_no_logs
def test_embed_gif():
    assert b'/Filter /DCTDecode' not in FakeHTML(
        base_url=BASE_URL, string='<img src="pattern.gif">').write_pdf()


@assert_no_logs
def test_embed_jpeg():
    # JPEG-encoded image, embedded in PDF:
    assert b'/Filter /DCTDecode' in FakeHTML(
        base_url=BASE_URL, string='<img src="blue.jpg">').write_pdf()


@assert_no_logs
def test_embed_image_once():
    # Image repeated multiple times, embedded once
    assert FakeHTML(base_url=BASE_URL, string='''
      <img src="blue.jpg">
      <div style="background: url(blue.jpg)"></div>
      <img src="blue.jpg">
      <div style="background: url(blue.jpg) no-repeat"></div>
    ''').write_pdf().count(b'/Filter /DCTDecode') == 1


@assert_no_logs
def test_embed_images_from_pages():
    page1, = FakeHTML(base_url=BASE_URL, string='<img src="blue.jpg">').render().pages
    page2, = FakeHTML(
        base_url=BASE_URL, string='<img src="not-optimized.jpg">').render().pages
    document = Document(
        (page1, page2), metadata=DocumentMetadata(),
        font_config=FontConfiguration(), color_profiles={},
        url_fetcher=None, output_intent=None).write_pdf()
    assert document.count(b'/Filter /DCTDecode') == 2


@assert_no_logs
def test_document_info():
    pdf = FakeHTML(string='''
      <meta name=author content="I Me &amp; Myself">
      <title>Test document</title>
      <h1>Another title</h1>
      <meta name=generator content="Human after all">
      <meta name=keywords content="html ,\tcss,
                                   pdf,css">
      <meta name=description content="Blah… ">
      <meta name=dcterms.created content=2011-04-21T23:00:00Z>
      <meta name=dcterms.modified content=2013-07-21T23:46+01:00>
    ''').write_pdf()
    assert b'/Author (I Me & Myself)' in pdf
    assert b'/Title (Test document)' in pdf
    assert (
        b'/Creator <feff00480075006d0061006e00a00061'
        b'006600740065007200a00061006c006c>') in pdf
    assert b'/Keywords (html, css, pdf)' in pdf
    assert b'/Subject <feff0042006c0061006820260020>' in pdf
    assert b'/CreationDate (D:20110421230000Z)' in pdf
    assert b"/ModDate (D:20130721234600+01'00)" in pdf


@assert_no_logs
def test_embedded_files_attachments(tmp_path):
    absolute_tmp_path = tmp_path / 'some_file.txt'
    absolute_data = b'12345678'
    absolute_tmp_path.write_bytes(absolute_data)
    absolute_url = path2url(absolute_tmp_path)
    assert absolute_url.startswith('file://')

    relative_tmp_path = tmp_path / 'äöü.txt'
    relative_data = b'abcdefgh'
    relative_tmp_path.write_bytes(relative_data)

    pdf = FakeHTML(
        string=f'''
          <title>Test document</title>
          <meta charset="utf-8">
          <link
            rel="attachment"
            title="some file attachment äöü"
            href="
              data:,hi%20there
            ">
          <link rel="attachment" href="{absolute_url}">
          <link rel="attachment" href="{relative_tmp_path.name}">
          <h1>Heading 1</h1>
          <h2>Heading 2</h2>
        ''',
        base_url=tmp_path,
    ).write_pdf(
        attachments=[
            Attachment('data:,oob attachment', description='Hello'),
            'data:,raw URL',
            io.BytesIO(b'file like obj')
        ]
    )
    assert f'<{hashlib.md5(b"hi there").hexdigest()}>'.encode() in pdf
    assert b'/F (attachment.bin)' in pdf
    assert b'/UF (attachment.bin)' in pdf
    name = BOM_UTF16_BE + 'some file attachment äöü'.encode('utf-16-be')
    assert b'/Desc <' + name.hex().encode() + b'>' in pdf

    assert hashlib.md5(absolute_data).hexdigest().encode() in pdf
    assert absolute_tmp_path.name.encode() in pdf

    assert hashlib.md5(relative_data).hexdigest().encode() in pdf
    name = BOM_UTF16_BE + 'some file attachment äöü'.encode('utf-16-be')
    assert b'/Desc <' + name.hex().encode() + b'>' in pdf

    assert hashlib.md5(b'oob attachment').hexdigest().encode() in pdf
    assert b'/Desc (Hello)' in pdf
    assert hashlib.md5(b'raw URL').hexdigest().encode() in pdf
    assert hashlib.md5(b'file like obj').hexdigest().encode() in pdf

    assert b'/EmbeddedFiles' in pdf
    assert b'/Outlines' in pdf


@assert_no_logs
def test_attachments_data():
    pdf = FakeHTML(string='''
      <title>Test document 2</title>
      <meta charset="utf-8">
      <link rel="attachment" href="data:,some data">
    ''').write_pdf()
    md5 = f'<{hashlib.md5(b"some data").hexdigest()}>'.encode()
    assert md5 in pdf
    assert b'EmbeddedFiles' in pdf


@assert_no_logs
def test_attachments_data_with_anchor():
    pdf = FakeHTML(string='''
      <title>Test document 2</title>
      <meta charset="utf-8">
      <link rel="attachment" href="data:,some data">
      <h1 id="title">Title</h1>
      <a href="#title">example</a>
    ''').write_pdf()
    md5 = f'<{hashlib.md5(b"some data").hexdigest()}>'.encode()
    assert md5 in pdf
    assert b'EmbeddedFiles' in pdf


@assert_no_logs
def test_attachments_no_href():
    with capture_logs() as logs:
        pdf = FakeHTML(string='''
          <title>Test document 2</title>
          <meta charset="utf-8">
          <link rel="attachment">
        ''').write_pdf()
    assert b'Names' not in pdf
    assert b'Outlines' not in pdf
    assert len(logs) == 1
    assert 'Missing href' in logs[0]


@assert_no_logs
def test_attachments_none():
    pdf = FakeHTML(string='''
      <title>Test document 3</title>
      <meta charset="utf-8">
    ''').write_pdf()
    assert b'Names' not in pdf
    assert b'Outlines' not in pdf


@assert_no_logs
def test_annotations():
    pdf = FakeHTML(string='''
      <title>Test document</title>
      <meta charset="utf-8">
      <a
        download="test.txt"
        rel="attachment"
        href="data:,some data"
      >A link that lets you download an attachment</a>
    ''').write_pdf()

    assert hashlib.md5(b'some data').hexdigest().encode() in pdf
    assert b'/FileAttachment' in pdf
    assert b'/EmbeddedFiles' not in pdf
    assert b'test.txt' in pdf


@assert_no_logs
def test_annotations_base64():
    pdf = FakeHTML(string='''
      <title>Test document</title>
      <meta charset="utf-8">
      <a
        rel="attachment"
        href="data:text/plain;base64,c3VwZXI="
        download>A link that lets you download an attachment</a>
    ''').write_pdf()

    assert hashlib.md5(b'super').hexdigest().encode() in pdf
    assert b'/FileAttachment' in pdf
    assert b'/EmbeddedFiles' not in pdf
    assert b'c3VwZXI=' not in pdf
    assert b'attachment.bin' in pdf


@pytest.mark.parametrize(('style', 'media', 'bleed', 'trim'), [
    ('bleed: 30pt; size: 10pt',
     [-30, -30, 40, 40],
     [-10, -10, 20, 20],
     [0, 0, 10, 10]),
    ('bleed: 15pt 3pt 6pt 18pt; size: 12pt 15pt',
     [-18, -15, 15, 21],
     [-10, -10, 15, 21],
     [0, 0, 12, 15]),
])
@assert_no_logs
def test_bleed(style, media, bleed, trim):
    pdf = FakeHTML(string='''
      <title>Test document</title>
      <style>@page { %s }</style>
      <body>test
    ''' % style).write_pdf()
    assert f'/MediaBox {str(media).replace(",", "")}'.encode() in pdf
    assert f'/BleedBox {str(bleed).replace(",", "")}'.encode() in pdf
    assert f'/TrimBox {str(trim).replace(",", "")}'.encode() in pdf


@assert_no_logs
def test_default_rdf_metadata():
    pdf_document = FakeHTML(string='<body>test</body>').render()

    pdf_document.metadata.title = None

    pdf_bytes = pdf_document.write_pdf(
        pdf_variant='pdf/a-3b', pdf_identifier=b'example-bytes', uncompressed_pdf=True)
    assert b'<rdf:RDF xmlns:pdf="http://ns.adobe.com/pdf/1.3/"' in pdf_bytes


@assert_no_logs
def test_custom_rdf_metadata():
    def generate_rdf_metadata(*args, **kwargs):
        return b'TEST_METADATA'

    pdf_document = FakeHTML(string='<body>test</body>').render()

    pdf_document.metadata.title = None
    pdf_document.metadata.generate_rdf_metadata = generate_rdf_metadata

    pdf_bytes = pdf_document.write_pdf(
        pdf_variant='pdf/a-3b', pdf_identifier=b'example-bytes', uncompressed_pdf=True)
    assert b'TEST_METADATA' in pdf_bytes


@assert_no_logs
def test_pdf_a_attachments():
    html = '<title>test</title><link rel="attachment" href="data:,hi"><body>test'
    pdf_document = FakeHTML(string=html).render()
    pdf_bytes = pdf_document.write_pdf(
        pdf_variant='pdf/a-3b', pdf_identifier=b'example-bytes', uncompressed_pdf=True)
    assert pdf_bytes.count(b'AFRelationship') == 1
    assert re.search(rb'/AF \[\d+ \d+ R\]', pdf_bytes)


@assert_no_logs
def test_color_spaces_with_icc_output_intent():
    shading_pdf = FakeHTML(string='''
      <style>html { background: linear-gradient(red, blue) }</style>
    ''').write_pdf(output_intent='srgb')
    group_pdf = FakeHTML(string='''
      <div style="width: 1px; height: 1px; background: red; opacity: .5"></div>
    ''').write_pdf(output_intent='srgb')

    profile = rb'\[/ICCBased \d+ 0 R\]'
    assert re.search(rb'/ShadingType 2/ColorSpace ' + profile, shading_pdf)
    assert re.search(rb'/Group <<[^>]+/CS ' + profile, group_pdf)


@assert_no_logs
def test_font_descent_ascent():
    pdf = FakeHTML(string='''
      <html style="font-family: weasyprint">abc
    ''').write_pdf()
    assert b'/Descent -200' in pdf
    assert b'/Ascent 800' in pdf


@assert_no_logs
def test_font_unicode_range():
    pdf = FakeHTML(string='''<html><head><style>
        @font-face {
          src: url(weasyprint.otf);
          font-family: unicode-range;
          unicode-range: u+0040-005F;
        }
        @font-face {
          src: url(weasyprint.otf);
          font-family: unicode-range;
          unicode-range: u+0060-007E;
        }
        html { font-family: unicode-range }
      </style></head><body>Aa</body></html>''', base_url=BASE_URL).write_pdf()
    assert pdf.count(b'/FontName') == 2


@assert_no_logs
def test_font_unicode_range_different():
    pdf = FakeHTML(string='''<html><head><style>
        @font-face {
          src: url(weasyprint.otf);
          font-family: unicode-range-diff;
          unicode-range: u+0040-005F;
        }
        @font-face {
          src: url(weasyprint.woff);
          font-family: unicode-range-diff;
          unicode-range: u+0060-007E;
        }
        html { font-family: unicode-range-diff }
      </style></head><body>Aa</body></html>''', base_url=BASE_URL).write_pdf()
    assert pdf.count(b'/FontName') == 2


@assert_no_logs
def test_pdf_tags_inline_table():
    # Regression test for #2601.
    FakeHTML(string='''
      <html lang="en"><table style="display: inline"><td>abc
    ''').write_pdf(pdf_tags=True)


@assert_no_logs
def test_pdf_tags_anonymous_table_cells():
    # Regression test for #2726.
    pdf = FakeHTML(string='''
      <html lang="en"><table><tr><th>a<div>b</th><td>a<p>b</p>
    ''').write_pdf(pdf_tags=True)
    assert pdf.count(b'/TH') == 1
    assert pdf.count(b'/TD') == 1


@assert_no_logs
def test_pdf_tags_split_table_with_caption():
    # Regression test for #2761.
    FakeHTML(string='''
      <html lang="en" style="font: 2px/1 weasyprint">
        <style>@page { size: 3px }</style>
        <table><caption>caption</caption><tr><td>td</td></tr></table>
      </html>
    ''').write_pdf(pdf_tags=True)


@assert_no_logs
def test_pdf_tags_nested_lists_order():
    # Regression test for #2874.
    pdf = FakeHTML(string='''
      <html lang=fr><ul>
        <li>a</li>
        <li>
          ba
          <ul>
            <li>b1</li>
            <li>b2</li>
          </ul>
          bb
        </li>
        <li>c</li>
      </ul>
    ''').write_pdf(pdf_tags=True)
    list_children = re.findall(b'/S ?/L ?/K.*\\[(.*)\\]', pdf)
    for children in list_children:
        numbers = [int(number) for number in re.findall(b'[1-9][0-9]*', children)]
        assert sorted(numbers) == numbers


def test_pdf_tags_table_headers():
    pdf = FakeHTML(string='''
      <html lang="fr">
        <table>
          <thead>
            <th></th><th>1</th><th>2</th><th>3</th>
          </thead>
          <tr>
            <th scope="row">1</th><td>1-1</td><td>1-2</td>
          </tr>
          <tr>
            <th scope="row">2</th><td>2-1</td><td rowspan="2">2/3-2</td><td>2-3</td>
          </tr>
          <tr>
            <th scope="row">3</th><td>3-1</td><td>3-3</td>
          </tr>
          <tr>
            <th scope="row">4</th><td colspan="3">4-1/2/3</td>
          </tr>
        </table>
      </html>
    ''').write_pdf(pdf_tags=True, uncompressed_pdf=True)
    assert pdf.count(b'/RowSpan 2') == 1
    assert pdf.count(b'/ColSpan 3') == 1
    id = re.findall(b'(.+) 0 obj\n.*/S /Table', pdf)[0].decode()
    assert f'[({id}-1-0) ({id}-0-1)]'.encode() in pdf
    assert f'[({id}-2-0) ({id}-3-0) ({id}-0-2)]'.encode() in pdf
    assert f'[({id}-4-0) ({id}-0-1) ({id}-0-2) ({id}-0-3)]'.encode() in pdf


@pytest.mark.parametrize(('html', 'fields'), [
    ('<input>', ['/Tx', '/V ()']),
    ('<input value="">', ['/Tx', '/V ()']),
    ('<input type="checkbox">', ['/Btn']),
    ('<input type="radio">',
     ['/Btn', '/V /Off', '/AS /Off', '/Ff 49152']),
    ('<input checked type="radio" name="foo" value="value">',
     ['/Btn', '/T (foo)', '/V /0', '/AS /0']),
    ('<form><input type="radio" name="foo" value="v0"></form>'
     '<form><input checked type="radio" name="foo" value="v1"></form>',
     ['/Btn', '/AS /0', '/V /0', '/AS /Off', '/V /Off']),
    ('<textarea></textarea>', ['/Tx', '/V ()']),
    ('<select><option value="a">A</option></select>', ['/Ch', '/Opt']),
    ('<select>'
     '<option value="a">A</option>'
     '<option value="b" selected>B</option>'
     '</select>', ['/Ch', '/Opt', '/V (b)']),
    ('<select multiple>'
     '<option value="a">A</option>'
     '<option value="b" selected>B</option>'
     '<option value="c" selected>C</option>'
     '</select>', ['/Ch', '/Opt', '[(b) (c)]']),
    ('<form><input name=name>', ['/TU (name)']),
    ('<form><input name=name id=input>', ['/TU (name)']),
    ('<form><input name=name placeholder=placeholder>', ['/TU (placeholder)']),
    ('<form><input placeholder=placeholder title=title>', ['/TU (title)']),
    ('<form><label for=input>\nLabel\n</label><input id=input>', ['/TU (Label)']),
    ('<form><label>\nLabel\n<input name=name id=input>', ['/TU (Label)']),
    ('<form><label><input name=name> Label </label>', ['/TU (Label)']),
    ('<button>test', ['/Btn']),
    ('<form action="/" method="post"><input type="submit">', ['/FT /Btn', '/F (/)']),
    ('<form action="/" method="get"><button>test', ['/FT /Btn', '/F (/)']),
])
def test_pdf_forms(html, fields):
    pdf = FakeHTML(string=html).write_pdf(pdf_forms=True, uncompressed_pdf=True)
    assert b'AcroForm' in pdf
    for field in fields:
        assert field.encode() in pdf


def test_pdf_forms_submit_before_input():
    html = '<form action="/" method="post"><input type="submit"><input name="test">'
    pdf = FakeHTML(string=html).write_pdf(pdf_forms=True, uncompressed_pdf=True)
    assert b'AcroForm' in pdf
    assert b'/Fields []' not in pdf


@assert_no_logs
def test_pdf_ua_2_namespace_type():
    # Regression test for #2786.
    pdf = FakeHTML(string='<html lang="en"><body>abc').write_pdf(
        pdf_variant='pdf/ua-2', uncompressed_pdf=True)
    assert b'/Type /Namespace' in pdf


@assert_no_logs
def test_svg_gradient_color_ops_before_path():
    # Regression test for #2762. SVG gradient color-setting operators
    # (CS/SCN) must appear before path-construction operators (m/l/c/re),
    # per ISO 32000-1 §8.5.2.1 — color operators are forbidden in the
    # path object state.
    pdf = FakeHTML(string='''
      <svg viewBox="0 0 100 10" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="g">
            <stop stop-color="transparent" offset="0"/>
            <stop stop-color="#008dd4" offset="1"/>
          </linearGradient>
        </defs>
        <path d="M 0,5 h 100" fill="none" stroke="url(#g)" stroke-width="10"/>
      </svg>
    ''').write_pdf()
    cs_offset = pdf.find(b'/Pattern CS')
    assert cs_offset != -1
    lineto_offset = pdf.find(b'100 5 l')
    assert lineto_offset != -1
    assert cs_offset < lineto_offset


@assert_no_logs
def test_links_note():
    pdf = FakeHTML(string='''
      <style>
        @page {
          @note-area {
            content: element(sidenotes, all-once);
          }
        }
        span {
          display: block;
          position: note(sidenotes);
        }
      </style>
      <div>abc<span>de</span>fgh<span>ij</span></div>''').write_pdf()
    assert b'/Dest (note-1)' in pdf


@assert_no_logs
def test_debug_variant():
    pdf = FakeHTML(string='<div id="lipsum">abc</div>').write_pdf(
        pdf_variant='debug', uncompressed_pdf=True)
    assert b'/T (lipsum)' in pdf
    assert b'/Dest (lipsum)' in pdf
