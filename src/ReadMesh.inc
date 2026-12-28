    // Bake node transformations into mesh space and keep winding and face order.
    Assimp::Importer importer;
    auto scene = importer.ReadFile(file.expanded().toStdString(),
       aiProcess_Triangulate | aiProcess_PreTransformVertices | aiProcess_ValidateDataStructure);
    if (!scene || !scene->HasMeshes()) {
      throw IException(IException::Io, "Cannot read target mesh [" + file.expanded() +
                       "]: " + QString::fromUtf8(importer.GetErrorString()), _FILEINFO_);
    }
    auto mesh = std::make_shared<WinMesh>();
    for (unsigned int m = 0; m < scene->mNumMeshes; ++m) {
      auto part = scene->mMeshes[m];
      if (mesh->cloud.size() + part->mNumVertices > INT_MAX)
        throw IException(IException::Io, "Target mesh exceeds the Embree index range", _FILEINFO_);
      uint32_t offset = static_cast<uint32_t>(mesh->cloud.size());
      for (unsigned int i = 0; i < part->mNumVertices; ++i) {
        const auto &p = part->mVertices[i];
        mesh->cloud.emplace_back(p.x, p.y, p.z);
      }
      for (unsigned int f = 0; f < part->mNumFaces; ++f) {
        const auto &face = part->mFaces[f];
        if (face.mNumIndices != 3) continue;
        auto ids = face.mIndices;
        mesh->polygons.push_back({{offset+ids[0], offset+ids[1], offset+ids[2]}});
      }
    }
    if (mesh->polygons.empty())
      throw IException(IException::Io, "No triangles in [" + file.expanded() + "]", _FILEINFO_);
