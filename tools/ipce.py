"""File-backed IPCE projects on Windows."""
from layout import a

def adapt(name,s):
    if name.endswith('/Cube/Cube.cpp'):
        # Match the API contract and relocateDnData. The original guard threw
        # for external labels, the only objects containing the ^DnFile keyword.
        begin=s.index('  FileName Cube::externalCubeFileName() const {')
        end=s.index('\n  }',begin)
        body=s[begin:end]
        old='if (labelsAttached() == ExternalLabel)'
        assert body.count(old)==1
        return s[:begin]+body.replace(old,'if (labelsAttached() != ExternalLabel)')+s[end:]
    if name.endswith(('/Image/Image.cpp','/Shape/Shape.cpp')):
        # In a self-contained project the .ecub label and its sibling DN cube
        # must move together. Copy DN bytes without re-encoding the data,
        # deliberately retaining the original internal blobs and scaling.
        var='origImage' if name.endswith('/Image.cpp') else 'origShape'
        begin=s.index('Cube dnFile(',s.index('void '+var[4:]+'::copyToNewProjectRoot('))
        end=s.index('newExternalLabel->relocateDnData(newDnFileName.name());',begin)
        s='#include <QFile>\n'+s[:begin]+'''const auto dnName = '''+var+'''.externalCubeFileName().name();
          FileName newDnFileName(newExternalLabelFileName.path() + "/" + dnName);
          QFile payload(FileName(m_fileName).path() + "/" + dnName);
          if (!payload.copy(newDnFileName.expanded())) {
            throw IException(IException::Io, tr("Could not copy DN file [%1] to [%2]: %3")
                .arg(payload.fileName(),newDnFileName.expanded(),payload.errorString()),_FILEINFO_);
          }
          '''+s[end:]
    if name.endswith('/Control/Control.h'):
        # The serialized control identifier belongs to its containing project.
        old='class Control : public QObject {'
        assert s.count(old)==1
        return s.replace(old,old+'\n    friend class Project;')
    if name.endswith('/Image/Image.cpp'):
        old='m_id = new QUuid(id);'
        assert s.count(old)==1
        return s.replace(old,'if (m_id) *m_id = QUuid(id);\n    else m_id = new QUuid(id);')
    if not name.endswith('/Project/Project.cpp'):return s
    # Do not infer orphaned files from the indentation of XML text and
    # remove whole saved user directories when closing a project.
    begin=s.index('    // We need to look through the project.xml')
    end=s.index('    try {',s.index('      projectXml.close();',begin))
    s=s[:begin]+'''    // Clear the in-memory indices along with their corresponding lists.
    m_activeControl = nullptr;
    m_activeImageList = nullptr;
    m_idToImageMap->clear();
    m_idToShapeMap->clear();
    m_idToControlMap->clear();
    m_idToBundleSolutionInfoMap->clear();

'''+s[end:]
    # The loader is a Project member now. Read into this project directly
    # instead of dereferencing the uninitialized m_project of the old handler.
    start=s.index('  void Project::readProjectXml(')
    end=s.index('  QProgressBar *Project::progress()',start)
    s=s[:start]+(a/'src/ProjectRead.inc').read_text()+s[end:]
    # Sync list loading must balance the counters and ownership of the mutex
    # exactly as asynchronous ImageReader and ShapeReader do.
    for kind in ('Image','Shape'):
        param='new'+kind+'s'
        anchor='  void Project::add'+kind+'s('+kind+'List '+param+') {'
        assert s.count(anchor)==1
        count='m_num'+kind+'sCurrentlyReading'
        mutex='m_'+kind.lower()+'ReadingMutex'
        s=s.replace(anchor,anchor+'\n    if ('+param+'.isEmpty()) return;\n    if ('+count+' == 0) '+
                    mutex+'->lock();\n    '+count+' += '+param+'.count();')
    return '''#include <memory>
#include <vector>
#include <type_traits>
#include <QDataStream>
#include <QColor>
#include <QUuid>
#include "Image.h"
#include "ControlDisplayProperties.h"
#include "ImageDisplayProperties.h"
#include "ShapeDisplayProperties.h"
'''+s
