// Development regression. Use an empty working directory.
#include "Pvl.h"
#include "PvlGroup.h"
#include "PvlObject.h"
#include "IException.h"
#include <QCoreApplication>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>

using Isis::Pvl;
static int checks=0;
static void verify(bool value, const char *why) {
  if (!value) throw std::runtime_error(why);
  ++checks;
}

static std::string render(Pvl &value) {
  std::ostringstream os;
  os << value;
  return os.str();
}

static void missing(Pvl &value) {
  auto *before=value.formatTemplate();
  bool raised=false;
  try { value.setFormatTemplate("no-such-format.pft"); }
  catch (const Isis::IException &) { raised=true; }
  verify(raised && before==value.formatTemplate(),"failed file load lost previous template");
}

static int run() {
  const char *data="Object = Frame\nGroup = Channel\nLater = 2\nFirst = 1\nEnd_Group\n"
                   "End_Object\nGroup = Summary\nLast = 4\nStart = 3\nEnd_Group\nEnd\n";
  const char *pattern="Object = Frame\nGroup = Channel\nFirst = 0\nLater = 0\nEnd_Group\n"
                      "End_Object\nGroup = Summary\nStart = 0\nLast = 0\nEnd_Group\nEnd\n";
  std::ofstream out("sort.pft");
  out << pattern;
  out.close();
  verify(out.good(),"template file");
  Pvl borrowed;
  borrowed.fromString(pattern);
  Pvl kept;
  kept.setFormatTemplate("sort.pft");
  std::string reordered;
  {
    Pvl a;
    a.fromString(data);
    const auto original=render(a);
    verify(original.find("Later")<original.find("First"),"initial ordering");
    missing(a);
    a.setFormatTemplate("sort.pft");
    auto *owned=a.formatTemplate();
    reordered=render(a);
    verify(reordered.find("First")<reordered.find("Later") &&
           reordered.find("Start")<reordered.find("Last"),"nested ordering");
    verify(!a.object(0).hasFormatTemplate() && !a.group(0).hasFormatTemplate() &&
           !a.object(0).group(0).hasFormatTemplate(),"dangling nested template");
    missing(a);
    verify(render(a)==reordered && a.formatTemplate()==owned,"failed replacement");
    Pvl copy(a);
    verify(copy.formatTemplate() && copy.formatTemplate()!=owned,"copy shares ownership");
    kept=a;
    verify(kept.formatTemplate() && kept.formatTemplate()!=owned,"assignment shares ownership");
    auto *identity=kept.formatTemplate();
    kept=static_cast<const Pvl &>(kept);
    verify(kept.formatTemplate()==identity && render(kept)==reordered,"self assignment");
    for (int i=0;i<32;++i) {
      a.setFormatTemplate("sort.pft");
      verify(render(a)==reordered,"template replacement");
    }
    a.setFormatTemplate(borrowed);
    missing(a);
    verify(a.formatTemplate()==&borrowed && render(a)==reordered,"borrowed template");
    Pvl alias(a);
    verify(alias.formatTemplate()==&borrowed && render(alias)==reordered,"borrowed copy");
    verify(render(copy)==reordered,"copy lost template after owner changed");
    Pvl other;
    other.fromString(data);
    other.setFormatTemplate("sort.pft");
    other=a;
    verify(other.formatTemplate()==&borrowed && render(other)==reordered,"owned to borrowed");
    Pvl borrower;
    borrower.fromString(data);
    borrower.setFormatTemplate(*static_cast<Pvl *>(kept.formatTemplate()));
    kept=borrower;
    verify(kept.formatTemplate()==identity && render(kept)==reordered,"assignment via alias");
    kept.setFormatTemplate(*static_cast<Pvl *>(identity));
    verify(render(kept)==reordered,"reusing an owned template");
  }
  verify(render(kept)==reordered,"assignment outlived source");
  Isis::PvlGroup child("Summary");
  kept.group(0).setFormatTemplate(child);
  verify(render(kept)==reordered && kept.group(0).formatTemplate()==&child,
         "nested caller template changed");
  std::cout << checks << " PVL ownership and ordering checks passed\n";
  return 0;
}

int main(int argc,char **argv) {
  QCoreApplication app(argc,argv);
  try { return run(); }
  catch (const std::exception &e) { std::cerr << e.what() << '\n';return 1; }
}
