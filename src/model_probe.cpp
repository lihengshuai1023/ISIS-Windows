// Exercise the CSM plugin API without ISIS's higher-level camera or labels.
// Use a fixed probe point in each public test ISD. The Linux and native
// Windows probes must agree after serializing and reopening the model.
#include <csm/Plugin.h>
#include <csm/Isd.h>
#include <csm/Model.h>
#include <csm/RasterGM.h>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#else
#include <dlfcn.h>
#endif

static void print(const char *name, std::initializer_list<double> values) {
  std::cout << name;
  for (double x : values) {
    if (!std::isfinite(x)) throw std::runtime_error("Non-finite geometry");
    std::cout << ' ' << x;
  }
  std::cout << '\n';
}

int main(int argc, char **argv) try {
  if (argc != 6) return 2;
#ifdef _WIN32
  SetDllDirectoryW(L"");
  if (!LoadLibraryW(L"UsGsAstro.dll")) throw std::runtime_error("USGSCSM load failed");
#else
  if (!dlopen("libusgscsm.so", RTLD_NOW|RTLD_GLOBAL)) throw std::runtime_error(dlerror());
#endif
  const auto *plugin=csm::Plugin::findPlugin("UsgsAstroPluginCSM");
  if (!plugin) throw std::runtime_error("Plugin registration failed");
  std::unique_ptr<csm::Model> original(plugin->constructModelFromISD(csm::Isd(argv[1]),argv[2]));
  if (!original) throw std::runtime_error("Model construction failed");
  const auto state=original->getModelState();
  std::unique_ptr<csm::Model> reopened(plugin->constructModelFromState(state));
  auto *raster=dynamic_cast<csm::RasterGM *>(reopened.get());
  if (!raster || raster->getModelName()!=original->getModelName())
    throw std::runtime_error("Model state round trip failed");
  std::cout << std::setprecision(17) << "model " << raster->getModelName() << '\n';
  const auto p=csm::ImageCoord(std::stod(argv[3]),std::stod(argv[4]));
  auto size=raster->getImageSize();
  print("size",{size.line,size.samp});
  if (std::string(argv[5])=="state") return 0;
  auto locus=raster->imageToRemoteImagingLocus(p);
  print("position",{locus.point.x,locus.point.y,locus.point.z});
  print("direction",{locus.direction.x,locus.direction.y,locus.direction.z});
  auto ground=raster->imageToGround(p,0.0);
  print("ground",{ground.x,ground.y,ground.z});
  if (std::string(argv[5])=="origin") {
    auto elevated=raster->imageToGround(p,100.0);
    print("ground100",{elevated.x,elevated.y,elevated.z});
  }
  auto inverse=raster->groundToImage(ground);
  print("inverse",{inverse.line,inverse.samp});
  return 0;
} catch (const std::exception &error) {
  std::cerr << error.what() << '\n';
  return 1;
}
