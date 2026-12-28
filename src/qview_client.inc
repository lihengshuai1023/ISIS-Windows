  if (newWindow < 0) {
    QLocalSocket peer;
    peer.connectToServer("isis-qview-" + Application::UserName());
    if (peer.waitForConnected(500)) {
      QByteArray message;
      for (int i=1; i<argc; ++i) {
        QString path = FileName(QString::fromUtf8(argv[i])).expanded();
        message += QFileInfo(path).absoluteFilePath().toUtf8();
        message += char(27);
      }
      message.append("raise").append('\0');
      if (peer.write(message) == message.size() &&
          (!peer.bytesToWrite() || peer.waitForBytesWritten(3000)) &&
          (peer.bytesAvailable() || peer.waitForReadyRead(3000)) &&
          peer.readAll() == "OK") return 0;
    }
  }
