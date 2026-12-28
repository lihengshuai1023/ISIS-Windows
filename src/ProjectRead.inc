// Read the same V10 XML list files that the corresponding save methods write.
// The Qt 6 upstream reader consumed the root only. In particular it never visited
// the image, control, shape and template lists nested below the project node.
  void Project::readProjectXml(QXmlStreamReader *xmlReader) {
    auto &xml = *xmlReader;
    auto invalid = [](const QString &message) {
      throw IException(IException::Io, message, _FILEINFO_);
    };
    if (!xml.readNextStartElement() || xml.name() != "project")
      invalid(tr("Missing IPCE project root."));
    const QString projectName = xml.attributes().value("name").toString();
    if (!projectName.isEmpty()) setName(projectName);
    const QString root = QDir(projectRoot()).canonicalPath();
    auto child = [&](const QString &parent, const QString &leaf) -> QString {
      // List paths and member file names in the V10 writer are single components.
      // External image DN data are resolved by Cube, not by this XML reader.
      if (root.isEmpty() || leaf.isEmpty() || leaf == "." || leaf == ".." ||
          leaf.contains('/') || leaf.contains('\\') || leaf.contains(':') ||
          leaf.contains(QChar::Null))
        invalid(tr("Invalid project member [%1].").arg(leaf));
      const QString path = QFileInfo(QDir(parent).filePath(leaf)).canonicalFilePath();
      if (path.isEmpty() || !path.startsWith(root + "/",Qt::CaseInsensitive))
        invalid(tr("Missing project member or path outside project [%1/%2].").arg(parent,leaf));
      return path;
    };
    // DisplayProperties::save writes QMap<int,QVariant>. Restrict the decoder
    // to the bounded, fixed-width color and boolean fields emitted by IPCE.
    // Never deserialize an arbitrary type named by a project file.
    auto decodeDisplay = [](const QString &text, QMap<int,QVariant> &values) {
      auto hex = text.trimmed().toLatin1();
      if (hex.isEmpty()) return true;
      if (hex.size()>1024 || hex.size()%2) return false;
      auto bytes = QByteArray::fromHex(hex);
      if (bytes.size()*2!=hex.size()) return false;
      QDataStream stream(bytes);
      quint32 count=0;
      stream >> count;
      if (count>6) return false;
      for (quint32 i=0; i<count; ++i) {
        qint32 key=0;
        quint32 type=0;
        quint8 isNull=0;
        stream >> key >> type >> isNull;
        if (isNull || values.contains(key)) return false;
        if (key==1 && type==QMetaType::QColor) {
          QColor color;
          stream >> color;
          if (!color.isValid()) return false;
          values.insert(key,color);
        }
        else if ((key==2 || key==4 || key==8 || key==16 || key==32) && type==QMetaType::Bool) {
          quint8 flag=0;
          stream >> flag;
          if (flag>1) return false;
          values.insert(key,bool(flag));
        }
        else return false;
      }
      return stream.status()==QDataStream::Ok && stream.atEnd();
    };
    QString activeImages, activeNet;
    auto loadList = [&](const QString &kind) {
      const auto attr = xml.attributes();
      const QString group = attr.value("name").toString();
      const QString path = attr.value("path").toString();
      QString directory, listFile, listRoot, member, templateType;
      if (kind == "imageList") {
        directory = child(imageDataRoot(),path);
        listFile = "images.xml"; listRoot = "images"; member = "image";
      }
      else if (kind == "shapeList") {
        directory = child(shapeDataRoot(),path);
        listFile = "shapes.xml"; listRoot = "shapes"; member = "shape";
      }
      else if (kind == "controlList") {
        directory = child(cnetRoot(),path);
        listFile = "controlNetworks.xml"; listRoot = "controls"; member = "controlNet";
      }
      else {
        templateType = kind == "mapTemplateList" ? "maps" : "registrations";
        directory = child(child(templateRoot(),templateType),group);
        listFile = "templates.xml"; listRoot = "templates"; member = "template";
      }
      QFile manifest(child(directory,listFile));
      if (!manifest.open(QIODevice::ReadOnly)) invalid(manifest.errorString());
      QXmlStreamReader entries(&manifest);
      if (!entries.readNextStartElement() || entries.name() != listRoot)
        invalid(tr("Wrong root in project list [%1].").arg(manifest.fileName()));

      ImageList images(group,path);
      ShapeList shapes(group,path);
      std::unique_ptr<TemplateList> templates;
      if (!templateType.isEmpty()) templates.reset(new TemplateList(group,templateType,templateType + "/" + group));
      std::vector<std::unique_ptr<Image>> imageItems;
      std::vector<std::unique_ptr<Shape>> shapeItems;
      std::vector<std::unique_ptr<Template>> templateItems;
      while (entries.readNextStartElement()) {
        if (entries.name() != member) {
          entries.skipCurrentElement();
          continue;
        }
        const QString file = child(directory,entries.attributes().value("fileName").toString());
        const QUuid uid(entries.attributes().value("id").toString());
        QString display;
        QMap<int,QVariant> values;
        while (entries.readNextStartElement()) {
          if (entries.name() == "displayProperties") {
            display = entries.attributes().value("displayName").toString();
            if (!decodeDisplay(entries.readElementText(),values)) {
              values.clear();
              this->directory()->showWarning(tr("Ignored unrecognized display settings for [%1].").arg(file));
            }
          }
          else entries.skipCurrentElement();
        }
        auto restore = [&](auto *props) {
          using Props = std::remove_pointer_t<decltype(props)>;
          if (!display.isEmpty()) props->setDisplayName(display);
          if (values.contains(Props::Color)) props->setColor(values.value(Props::Color).template value<QColor>());
          if (values.contains(Props::Selected)) props->setSelected(values.value(Props::Selected).toBool());
          if (values.contains(Props::ShowLabel)) props->setShowLabel(values.value(Props::ShowLabel).toBool());
          if constexpr (std::is_same_v<Props,ImageDisplayProperties>) {
            if (values.contains(Props::ShowDNs)) props->setShowDNs(values.value(Props::ShowDNs).toBool());
            if (values.contains(Props::ShowFill)) props->setShowFill(values.value(Props::ShowFill).toBool());
            if (values.contains(Props::ShowOutline)) props->setShowOutline(values.value(Props::ShowOutline).toBool());
          }
        };
        if (member == "image") {
          auto image = std::make_unique<Image>(file);
          if (!uid.isNull()) image->setId(uid.toString());
          restore(image->displayProperties());
          image->closeCube();
          images.append(image.get());
          imageItems.push_back(std::move(image));
        }
        else if (member == "shape") {
          auto shape = std::make_unique<Shape>(file);
          if (!uid.isNull()) shape->setId(uid.toString(QUuid::WithoutBraces));
          restore(shape->displayProperties());
          shape->closeCube();
          shapes.append(shape.get());
          shapeItems.push_back(std::move(shape));
        }
        else if (member == "controlNet") {
          auto control = std::make_unique<Control>(this,file);
          if (!uid.isNull()) *control->m_id = uid;
          restore(control->displayProperties());
          addControl(control.release());
        }
        else {
          auto item = std::make_unique<Template>(file,templateType,group);
          templates->append(item.get());
          templateItems.push_back(std::move(item));
        }
      }
      if (entries.hasError()) invalid(manifest.fileName() + ": " + entries.errorString());
      if (!images.isEmpty()) {
        for (auto &item: imageItems) item.release();
        addImages(images);
      }
      if (!shapes.isEmpty()) {
        for (auto &item: shapeItems) item.release();
        addShapes(shapes);
      }
      if (templates) {
        for (auto &item: templateItems) item.release();
        addTemplates(templates.release());
      }
      if (member == "controlNet") {
        auto *list = controlList(path);
        if (list && !group.isEmpty()) list->setName(group);
      }
      xml.skipCurrentElement();
    };

    while (xml.readNextStartElement()) {
      const auto section = xml.name().toString();
      if (section == "activeImageList" || section == "activeControl") {
        const QString name = xml.attributes().value("displayName").toString();
        if (section == "activeImageList") activeImages = name;
        else activeNet = name;
        xml.skipCurrentElement();
      }
      else if (section == "imageLists" || section == "controlNets" ||
               section == "shapeLists" || section == "mapTemplateLists" ||
               section == "regTemplateLists" || section == "results") {
        while (xml.readNextStartElement()) {
          const QString name = xml.name().toString();
          if (name == "imageList" || name == "controlList" || name == "shapeList" ||
              name == "mapTemplateList" || name == "regTemplateList") {
            loadList(name);
          }
          else if (section == "results" && name == "bundleSolutionInfo") {
            addBundleSolutionInfo(new BundleSolutionInfo(this,&xml));
          }
          else xml.skipCurrentElement();
        }
      }
      else xml.skipCurrentElement();
    }
    if (xml.hasError()) invalid(xml.errorString());
    if (!activeImages.isEmpty()) setActiveImageList(activeImages);
    if (!activeNet.isEmpty()) setActiveControl(activeNet);
  }
