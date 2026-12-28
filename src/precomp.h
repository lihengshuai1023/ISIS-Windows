// Keep ubiquitous library headers in a PCH. Do not include client-specific headers.
#pragma once
#include <cmath>
#include <algorithm>
#include <cmath>
#include <list>
#include <map>
#include <set>
#include <cstdlib>
#include <cstdint>
#include <memory>
#include <string>
#include <iostream>
#include <fstream>
#include <sstream>
#include <filesystem>
#include <iomanip>
#include <vector>
#include <exception>
#include <QtCore/QObject>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QCoreApplication>
#include <QtCore/QMap>
#include <QtCore/QString>
#include <QtCore/QFileInfo>
#include <QtCore/QDateTime>
#include <QtCore/QVector>
#include <QtCore/QStringList>
#include <QtCore/QVariant>
#include <QtCore/QDebug>
#include <QtCore/QSharedPointer>
#include <QtCore/QTextStream>
#include <QtCore/QThread>
#include <QtCore/QRegularExpression>
#include <QtCore5Compat/QRegExp>
#include <QtGui/QColor>
#include <QtWidgets/QWidget>
#include <QtWidgets/QApplication>
#include <nlohmann/json.hpp>
#include <boost/foreach.hpp>
#include <boost/shared_ptr.hpp>
#include <Eigen/Core>

// Match the upstream x86_64 configuration used by SpecialPixel.h.
#include <bit>
static_assert(ISIS_LITTLE_ENDIAN == 1 && std::endian::native == std::endian::little);
static_assert(sizeof(double) == 8 && sizeof(float) == 4 && sizeof(unsigned int) == 4);
