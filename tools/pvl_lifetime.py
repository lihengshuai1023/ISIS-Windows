"""Preserve PVL ownership without changing exported types or data layout."""


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('Review PVL ownership near ' + old[:65])
    return source.replace(old, new)


def adapt(name, source):
    if name == 'Pvl.h':
        # The base destructor is not virtual. Only file-based templates
        # are owned, and those are always allocated as Pvl, not PvlContainer.
        return once(source, 'if(m_internalTemplate) delete m_formatTemplate;',
                    'if (m_internalTemplate) delete static_cast<Isis::Pvl *>(m_formatTemplate);')
    if name not in ('Pvl.cpp', 'PvlObject.cpp'):
        return source
    if name == 'Pvl.cpp':
        source = '#include <memory>\n' + source
        source = once(source, '''    m_internalTemplate = false;
    m_terminator = other.m_terminator;''', '''    m_terminator = other.m_terminator;
    m_internalTemplate = other.m_internalTemplate;
    if (m_internalTemplate)
      m_formatTemplate = new Pvl(*static_cast<const Pvl *>(other.m_formatTemplate));''')
        source = once(source, '''    if(m_internalTemplate) delete m_formatTemplate;
    m_internalTemplate = false;''', '''    if (m_formatTemplate == &temp) return;
    if (m_internalTemplate) delete static_cast<Pvl *>(m_formatTemplate);
    m_internalTemplate = false;''')
        source = once(source, '''    if(m_internalTemplate) delete m_formatTemplate;
    m_internalTemplate = true;
    m_formatTemplate = new Isis::Pvl(file);''', '''    // Parse first. A bad filename must leave the previous template
    // intact and must not make a borrowed reference appear owned.
    auto next = std::make_unique<Pvl>(file);
    if (m_internalTemplate) delete static_cast<Pvl *>(m_formatTemplate);
    m_formatTemplate = next.release();
    m_internalTemplate = true;''')
        source = once(source, '''    this->PvlObject::operator=(other);

    m_internalTemplate = other.m_internalTemplate;
    m_terminator = other.m_terminator;''', '''    if (this == &other) return *this;
    std::unique_ptr<Pvl> next;
    if (other.m_internalTemplate)
      next = std::make_unique<Pvl>(*static_cast<const Pvl *>(other.m_formatTemplate));
    auto *previous = m_formatTemplate;
    const bool owned = m_internalTemplate;
    try {
      PvlObject::operator=(other);
      m_terminator = other.m_terminator;
    }
    catch (...) {
      m_formatTemplate = previous;
      throw;
    }
    if (next) m_formatTemplate = next.release();
    // A borrower may reference our own template. Reusing that pointer
    // must not either delete it or lose its only owner.
    m_internalTemplate = other.m_internalTemplate || (owned && previous == m_formatTemplate);
    if (owned && previous != m_formatTemplate) delete static_cast<Pvl *>(previous);''')
    parent = 'pvl' if name == 'Pvl.cpp' else 'object'
    # Included templates live in a local copy within operator<<. Do not
    # leave their addresses (or a borrowed formatter) in the caller's data.
    for child in ('object', 'group'):
        node = f'{parent}.{child}(j)'
        original = f'''        {node}.setIndent({parent}.indent());
        {node}.setFormatTemplate(outTemplate.{child}(i));
        {node}.setFormat({parent}.format());
        os << {node} << {parent}.format()->formatEOL();
        {node}.setFormat(NULL);
        {node}.setIndent(0);'''
        source = once(source, original, f'''        auto formatted = {node};
        formatted.setIndent({parent}.indent());
        formatted.setFormatTemplate(outTemplate.{child}(i));
        formatted.setFormat({parent}.format());
        os << formatted << {parent}.format()->formatEOL();''')
    return source
