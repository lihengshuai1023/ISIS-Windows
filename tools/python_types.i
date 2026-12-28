// Python conversion code shared by astroset and isiscore.
// Each Python reference is owned until its final use, including error paths.
%{
#include <QVector>
#include <QString>
#include <QByteArray>
#include <nlohmann/json.hpp>
#include <memory>

namespace {
struct IsisPyDecref {
  void operator()(PyObject *obj) const { Py_DECREF(obj); }
};
using IsisPyRef = std::unique_ptr<PyObject,IsisPyDecref>;

static bool isisPyQString(PyObject *obj, QString &target) {
  if (!PyUnicode_Check(obj)) {
    PyErr_SetString(PyExc_ValueError,"Expected a string");
    return false;
  }
  Py_ssize_t length = 0;
  const char *ptr = PyUnicode_AsUTF8AndSize(obj,&length);
  if (!ptr) return false;
  target = QString::fromUtf8(ptr, length);
  return true;
}

static PyObject *isisQStringPy(const QString &value) {
  const QByteArray data = value.toUtf8();
  // QString::size counts UTF-16 code units. Python decodes bytes here.
  return PyUnicode_DecodeUTF8(data.constData(), data.size(), "strict");
}

static bool isisPyStrings(PyObject *obj, QVector<QString> &values) {
  if (!PySequence_Check(obj) || PyUnicode_Check(obj) || PyBytes_Check(obj)) {
    PyErr_SetString(PyExc_ValueError,"Expected a sequence of strings");
    return false;
  }
  IsisPyRef sequence(PySequence_Fast(obj,"Expected a sequence of strings"));
  if (!sequence) return false;
  Py_ssize_t count = PySequence_Fast_GET_SIZE(sequence.get());
  values.resize(count);
  for (Py_ssize_t i=0; i<count; ++i) {
    if (!isisPyQString(PySequence_Fast_GET_ITEM(sequence.get(),i),values[i])) return false;
  }
  return true;
}

static PyObject *isisStringsPy(const QVector<QString> &values) {
  IsisPyRef result(PyList_New(values.size()));
  if (!result) return nullptr;
  for (qsizetype i=0; i<values.size(); ++i) {
    PyObject *item = isisQStringPy(values.at(i));
    if (!item) return nullptr;
    PyList_SET_ITEM(result.get(),i,item);
  }
  return result.release();
}

template<class Json> static bool isisPyJson(PyObject *obj,Json &value) {
  if (!PyDict_Check(obj) && !PyList_Check(obj)) {
    PyErr_SetString(PyExc_TypeError,"Expected a JSON object or list");
    return false;
  }
  IsisPyRef mod(PyImport_ImportModule("json"));
  if (!mod) return false;
  IsisPyRef encoded(PyObject_CallMethod(mod.get(),"dumps","O",obj));
  if (!encoded) return false;
  Py_ssize_t count=0;
  const char *p=PyUnicode_AsUTF8AndSize(encoded.get(),&count);
  if (!p) return false;
  try { value=Json::parse(p,p+count); }
  catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError,e.what());
    return false;
  }
  return true;
}
template<class Json> static PyObject *isisJsonPy(const Json &value) {
  IsisPyRef mod(PyImport_ImportModule("json"));
  if (!mod) return nullptr;
  try {
    const auto encoded = value.dump();
    IsisPyRef text(PyUnicode_DecodeUTF8(encoded.data(),encoded.size(),"strict"));
    if (!text) return nullptr;
    return PyObject_CallMethod(mod.get(),"loads","O",text.get());
  }
  catch (const std::exception &e) {
    PyErr_SetString(PyExc_ValueError,e.what());
    return nullptr;
  }
}
}
%}

%typemap(in) nlohmann::json {
  if (!isisPyJson($input,$1)) SWIG_fail;
}
%typemap(typecheck,precedence=SWIG_TYPECHECK_MAP) nlohmann::json {
  $1 = PyDict_Check($input) || PyList_Check($input);
}
%typemap(out) nlohmann::json {
  $result = isisJsonPy($1);
  if (!$result) SWIG_fail;
}
// Use ordered_json itself for PVL so insertion order survives both directions.
%apply nlohmann::json { nlohmann::ordered_json };

%typemap(in) QString const & (QString value) {
  if (!isisPyQString($input,value)) SWIG_fail;
  $1 = &value;
}
%typemap(in) QString {
  if (!isisPyQString($input,$1)) SWIG_fail;
}
%typemap(typecheck,precedence=SWIG_TYPECHECK_STRING) QString, QString const & {
  $1 = PyUnicode_Check($input);
}
%typemap(out) QString {
  $result = isisQStringPy($1);
  if (!$result) SWIG_fail;
}
%typemap(out) QString const & {
  $result = isisQStringPy(*$1);
  if (!$result) SWIG_fail;
}

%typemap(in) QVector<QString> & (QVector<QString> values) {
  if (!isisPyStrings($input,values)) SWIG_fail;
  $1 = &values;
}
%typemap(in) QVector<QString> {
  if (!isisPyStrings($input,$1)) SWIG_fail;
}
%typemap(out) QVector<QString> & {
  $result = isisStringsPy(*$1);
  if (!$result) SWIG_fail;
}
%typemap(out) QVector<QString> {
  $result = isisStringsPy($1);
  if (!$result) SWIG_fail;
}
