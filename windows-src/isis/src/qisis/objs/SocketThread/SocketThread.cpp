// QLocalServer uses a named pipe on Windows. Limit the pipe to the current user.
#include "SocketThread.h"
#include "Application.h"
#include <QLocalServer>
#include <QLocalSocket>
#include <QElapsedTimer>
#include <memory>

namespace Isis {
SocketThread::SocketThread(QObject *parent) : QThread(parent) {}
SocketThread::~SocketThread() { stop(); wait(); }

void SocketThread::run() {
  QLocalServer server;
  server.setSocketOptions(QLocalServer::UserAccessOption);
  if (!server.listen("isis-qview-" + Application::UserName())) return;
  while (!p_done) {
    if (!server.waitForNewConnection(100)) continue;
    std::unique_ptr<QLocalSocket> peer(server.nextPendingConnection());
    if (!peer) continue;
    QElapsedTimer timer;
    timer.start();
    QByteArray request;
    while (!p_done && timer.elapsed() < 4000 && request.size() < 1024 * 1024) {
      if (!peer->bytesAvailable()) peer->waitForReadyRead(100);
      request += peer->readAll();
      if (request.endsWith('\0') || peer->state()==QLocalSocket::UnconnectedState) break;
    }
    if (!request.endsWith('\0') || request.size() > 1024 * 1024) continue;
    request.chop(1);
    auto files = QString::fromUtf8(request).split(QChar(27), Qt::SkipEmptyParts);
    if (files.isEmpty() || files.takeLast() != "raise") continue;
    for (const auto &file : files) emit newImage(file);
    emit focusApp();
    peer->write("OK");
    peer->waitForBytesWritten(1000);
  }
}
}
