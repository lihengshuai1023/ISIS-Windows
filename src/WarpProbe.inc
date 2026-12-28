    // Only the diagnostic runner opts in, within a private per-run workspace.
    // Store unrounded codes near a half-integer, never alter the output.
    static const bool traceRounding = qgetenv("ISIS_HIJITTER_KEEP_FIRST_PASS") == "1";
    QFile rounding;
    bool recordRounding=false;
    if (traceRounding && OutputCubes[0]->pixelType()==SignedWord) {
      const QString leaf=QFileInfo(OutputCubes[0]->fileName()).fileName();
      if (leaf.startsWith("raw") || leaf.startsWith("PSP_") || leaf.startsWith("ESP_")) {
        rounding.setFileName("trace-"+leaf+".raw");
        recordRounding=rounding.open(QIODevice::WriteOnly | QIODevice::Append);
      }
    }
