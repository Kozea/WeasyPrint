"""PDF tagging."""

from collections import defaultdict
from functools import partial

import pydyf

from ..formatting_structure import boxes
from ..layout.absolute import AbsolutePlaceholder
from ..logger import LOGGER


def add_tags(pdf, document, version, page_streams, destinations, bookmark_tree, matrix):
    """Add tag tree to the document."""

    # Add root structure.
    content_mapping = pydyf.Dictionary({})
    pdf.add_object(content_mapping)
    structure_root = pydyf.Dictionary({
        'Type': '/StructTreeRoot',
        'ParentTree': content_mapping.reference,
    })
    pdf.add_object(structure_root)
    structure_document = pydyf.Dictionary({
        'Type': '/StructElem',
        'S': b'/Document',
        'K': pydyf.Array(),
        'P': structure_root.reference,
    })
    pdf.add_object(structure_document)
    structure_root['K'] = pydyf.Array([structure_document.reference])
    pdf.catalog['StructTreeRoot'] = structure_root.reference

    # Add namespace for PDF 2.
    if str(version) >= '2.0':  # cast for bytes and None
        namespace = pydyf.Dictionary({
            'Type': '/Namespace',
            'NS': pydyf.String('http://iso.org/pdf2/ssn'),
        })
        pdf.add_object(namespace)
        structure_root['Namespaces'] = pydyf.Array([namespace.reference])
        structure_document['NS'] = namespace.reference

    # Map content.
    content_mapping['Nums'] = pydyf.Array()
    annotations = []
    for page_number, (page, stream) in enumerate(zip(document.pages, page_streams)):
        tags = stream._tags
        page_box = page._page_box

        # Prepare array for this page’s MCID-to-StructElem mapping.
        content_mapping['Nums'].append(page_number)
        content_mapping['Nums'].append(pydyf.Array())
        page_nums = {}

        # Map page box content.
        elements = _build_box_tree(
            page_box, structure_document, pdf, version, page_number, page_nums,
            annotations, tags, destinations, matrix)
        for element in elements:
            structure_document['K'].append(element.reference)
        assert not tags

        # Flatten page-local nums into global mapping.
        sorted_refs = [ref for _, ref in sorted(page_nums.items())]
        content_mapping['Nums'][-1].extend(sorted_refs)

    # Add annotations for links and widgets.
    start = len(document.pages)
    for i, (reference, annotation) in enumerate(annotations, start=start):
        content_mapping['Nums'].append(i)
        content_mapping['Nums'].append(reference)
        annotation['StructParent'] = i

    # Add required metadata.
    pdf.catalog['ViewerPreferences'] = pydyf.Dictionary({'DisplayDocTitle': 'true'})
    pdf.catalog['MarkInfo'] = pydyf.Dictionary({'Marked': 'true'})
    if 'Lang' not in pdf.catalog:
        LOGGER.error('Missing required "lang" attribute at the root of the document')
        pdf.catalog['Lang'] = pydyf.String()


def _get_pdf_tag(tag, pdf_version):
    """Get PDF tag corresponding to HTML tag."""
    if tag is None:
        return 'NonStruct'
    elif tag == 'div':
        return 'Div'
    elif tag == 'a':
        return 'Link'
    elif tag == 'em':
        return 'Em' if str(pdf_version) > '2.0' else 'Span'
    elif tag == 'strong':
        return 'Strong' if str(pdf_version) > '2.0' else 'Span'
    elif tag == 'span':
        return 'Span'
    elif tag in ('header', 'footer', 'main', 'figure', 'form', 'fieldset'):
        return 'Part'
    elif tag == 'aside':
        return 'Aside' if str(pdf_version) > '2.0' else 'Part'
    elif tag == 'article':
        return 'Art'
    elif tag == 'section':
        return 'Sect'
    elif tag == 'blockquote':
        return 'BlockQuote'
    elif tag == 'p':
        return 'P'
    elif tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
        return tag.upper()
    elif tag in ('dl', 'ul', 'ol'):
        return 'L'
    elif tag in ('li', 'dt', 'dd'):
        # TODO: dt should be different.
        return 'LI'
    elif tag in ('label', 'li::marker'):
        return 'Lbl'
    elif tag == 'table':
        return 'Table'
    elif tag in ('tr', 'th', 'td'):
        return tag.upper()
    elif tag in ('thead', 'tbody', 'tfoot'):
        return tag[:2].upper() + tag[2:]
    elif tag == 'img' or tag == '{http://www.w3.org/2000/svg}svg':
        return 'Figure'
    elif tag in ('caption', 'figcaption'):
        return 'Caption'
    else:
        return 'NonStruct'


def _build_box_tree(box, parent, pdf, version, page_number, nums, annotations, tags,
                    destinations, matrix):
    """Recursively build tag tree for given box and yield children."""

    _build = partial(
        _build_box_tree, pdf=pdf, version=version, page_number=page_number, nums=nums,
        annotations=annotations, tags=tags, destinations=destinations, matrix=matrix)

    # Special case for absolute elements.
    if isinstance(box, AbsolutePlaceholder):
        box = box._box

    element_tag = None if box.element is None else box.element_tag
    tag = _get_pdf_tag(element_tag, version)

    # Handle special cases.
    if element_tag in ('html', 'body') or isinstance(box, boxes.PageBox):
        # Avoid generate page, html and body boxes as a semantic node, yield children.
        if isinstance(box, boxes.ParentBox) and not isinstance(box, boxes.LineBox):
            for child in box.children:
                yield from _build(child, parent)
            return
    elif isinstance(box, boxes.MarginBox):
        # Build tree for margin boxes but don’t link it to main tree. It ensures that
        # marked content is mapped in document and removed from list. It could be
        # included in tree as Artifact, but that’s only allowed in PDF 2.0.
        for child in box.children:
            tuple(_build(child, parent))
        return
    elif tag in ('TD', 'TH'):
        # Ignore anonymous blocks created for table cells.
        if parent['S'] in (b'/TD', b'/TH'):
            tag = 'NonStruct'
    elif tag == 'LI':
        if parent['S'] == b'/LI':
            # Child of list item.
            tag = 'LBody'
        elif parent['S'] == b'/LBody':
            # TODO: Anonymous child of list item, could return children instead.
            tag = 'NonStruct'
        else:
            # Wrap marker and list body in list item.
            parent = pydyf.Dictionary({
                'Type': '/StructElem',
                'S': b'/LI',
                'K': pydyf.Array([]),
                'Pg': pdf.page_references[page_number],
                'P': parent.reference,
            })
            pdf.add_object(parent)
            has_marker = (
                box.children and box.children[0].element is not None and
                box.children[0].element_tag == 'li::marker')
            if has_marker:
                children = _build(box.children[0], parent)
                parent['K'].extend([child.reference for child in children])
                box = box.copy_with_children(box.children[1:])
            children = _build(box, parent)
            parent['K'].extend([child.reference for child in children])
            yield parent
            return

    # Create box element.
    element = pydyf.Dictionary({
        'Type': '/StructElem',
        'S': pydyf.name(tag),
        'K': pydyf.Array([]),
        'Pg': pdf.page_references[page_number],
        'P': parent.reference,
    })
    if identifier := box.element is not None and box.element.get('id'):
        if parent is None or parent.get('ID') != identifier:
            element['ID'] = pydyf.String(identifier)
    pdf.add_object(element)

    # Store tag in destination.
    anchors = [box.style['anchor']]
    if box.bookmark_anchor:
        anchors.append(f'{box.bookmark_anchor}-{page_number}')
    for anchor in anchors:
        if anchor and (destination := destinations.get(anchor)):
            if 'tag' not in destination:
                destination['tag'] = element

    # Handle special cases.
    if tag == 'Figure':
        # Add extra data for images.
        x1, y1 = box.content_box_x(), box.content_box_y()
        x2, y2 = x1 + box.width, y1 + box.height
        x1, y1 = matrix.transform_point(x1, y1)
        x2, y2 = matrix.transform_point(x2, y2)
        element['A'] = pydyf.Dictionary({
            'O': '/Layout',
            'BBox': pydyf.Array((x1, y1, x2, y2)),
        })
        # Add alternate text for images/figures.
        # If it's an SVG element, we look for the <title> element inside.
        # Otherwise, we revert to the "alt" attribute if its not an SVG.
        if box.element.tag == '{http://www.w3.org/2000/svg}svg':
            title_elem = box.element.find('{http://www.w3.org/2000/svg}title')
            if title_elem is not None and title_elem.text:
                element['Alt'] = pydyf.String(title_elem.text)
        elif alt := box.element.attrib.get('alt'):
            element['Alt'] = pydyf.String(alt)
        else:
            source = box.element.attrib.get('src', 'unknown')
            LOGGER.error('Image "%s" has no required alt description', source)
    elif tag == 'Table':
        # Use wrapped table as tagged box, and put captions in it.
        if box.is_table_wrapper:
            # Can be false if table has another display type.
            wrapper, table = box, box.get_wrapped_table()
            if table:
                box = table.copy_with_children([])
                for child in wrapper.children:
                    box.children.extend(child.children if child is table else [child])
    elif tag in ('TH', 'TD'):
        element['A'] = pydyf.Dictionary({'O': '/Table'})
        if box.colspan != 1:
            element['A']['ColSpan'] = box.colspan
        if box.rowspan != 1:
            element['A']['RowSpan'] = box.rowspan
        # Store table cell element to map headers to cells later.
        # TODO: don’t use the box to store this.
        box.mark = element
    elif tag == 'L' and str(version) >= '2.0':  # cast for bytes and None
        element['A'] = pydyf.Dictionary({
            'O': '/List',
            'ListNumbering': '/Ordered' if box.element.tag == 'ol' else '/Unordered',
        })

    # Include link annotations.
    if box.link_annotation:
        annotation = box.link_annotation
        object_reference = pydyf.Dictionary({
            'Type': '/OBJR',
            'Obj': annotation.reference,
            'Pg': pdf.page_references[page_number],
        })
        pdf.add_object(object_reference)
        annotations.append((element.reference, annotation))
        element['K'].append(object_reference.reference)

    # Include widget annotations.
    if box.widget_annotation:
        annotation = box.widget_annotation
        object_reference = pydyf.Dictionary({
            'Type': '/OBJR',
            'Obj': annotation.reference,
            'Pg': pdf.page_references[page_number],
        })
        pdf.add_object(object_reference)
        form_element = pydyf.Dictionary({
            'Type': '/StructElem',
            'S': b'/Form',
            'K': pydyf.Array([object_reference.reference]),
            'Pg': pdf.page_references[page_number],
            'P': element.reference,
        })
        pdf.add_object(form_element)
        annotations.append((form_element.reference, annotation))
        element['K'].append(form_element.reference)

    # Build tree for box children.
    for child in box.children:
        children = child.children if isinstance(child, boxes.LineBox) else [child]
        for child in children:
            if isinstance(child, boxes.TextBox):
                # Add marked element from the stream.
                kid = tags.pop(child)
                assert kid['mcid'] not in nums
                if tag == 'Link':
                    # Associate MCID directly with link reference.
                    element['K'].append(kid['mcid'])
                    nums[kid['mcid']] = element.reference
                else:
                    kid_element = pydyf.Dictionary({
                        'Type': '/StructElem',
                        'S': pydyf.name(kid['tag']),
                        'K': pydyf.Array([kid['mcid']]),
                        'Pg': pdf.page_references[page_number],
                        'P': element.reference,
                    })
                    pdf.add_object(kid_element)
                    element['K'].append(kid_element.reference)
                    nums[kid['mcid']] = kid_element.reference
            else:
                # Recursively build tree for child.
                if child.element_tag in ('ul', 'ol') and element['S'] == b'/LI':
                    # In PDFs, nested lists are linked to the parent list, but in
                    # HTML, nested lists are linked to a parent’s list item.
                    child_parent = parent
                else:
                    child_parent = element
                # Keep the current number of parent children, so that we can add the
                # new children before the possible grandchildren, for example for
                # lists.
                child_index = len(child_parent['K'])
                child_elements = _build(child, child_parent)
                child_parent['K'][child_index:child_index] = [
                    element.reference for element in child_elements]

    if isinstance(box, boxes.ReplacedBox):
        # Add replaced box.
        kid = tags.pop(box)
        element['K'].append(kid['mcid'])
        assert kid['mcid'] not in nums
        nums[kid['mcid']] = element.reference

    # Link table cells to related headers.
    if tag == 'Table':
        def _get_rows(table_box):
            for child in table_box.children:
                yield from [child] if child.element_tag == 'tr' else _get_rows(child)

        # Get headers and rows.
        column_headers = defaultdict(list)
        row_headers = defaultdict(list)
        rows = tuple(_get_rows(box))

        # Find column and row headers.
        colspans = defaultdict(int)
        for i, row in enumerate(rows):
            j = 0
            for cell in row.children:
                if cell.element is not None and cell.element_tag == 'th':
                    key = pydyf.String(f'{element.number}-{i}-{j}')
                    cell.mark['ID'] = key
                    if cell.element.attrib.get('scope') == 'row':
                        row_headers[i].append(key)
                    else:
                        column_headers[j].append(key)
                for _ in range(cell.colspan):
                    colspans[j] = cell.rowspan - 1
                    j += 1
                if colspans[j]:
                    j += 1
                    colspans[j] -= 1

        # Map headers to cells.
        colspans = defaultdict(int)
        for i, row in enumerate(rows):
            j = 0
            for cell in row.children:
                if cell.element is not None and cell.element_tag == 'td':
                    headers = [
                        header for span in range(cell.rowspan)
                        for header in row_headers[i+span]]
                    headers += [
                        header for span in range(cell.colspan)
                        for header in column_headers[j+span]]
                    cell.mark['A']['Headers'] = pydyf.Array(headers)
                for _ in range(cell.colspan):
                    colspans[j] = cell.rowspan - 1
                    j += 1
                if colspans[j]:
                    j += 1
                    colspans[j] -= 1

    yield element
