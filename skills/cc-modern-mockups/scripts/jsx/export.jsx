#include "lib.jsxinc"
// Экспорт монтажных областей активного документа.
// arguments = [диапазон «1-3,174» (индексы с 1), каталог, масштаб, png|jpg, ppi растровых эффектов (необязательно)]
// Файлы ложатся в <каталог>/<масштаб>x/<имя области>.<расш>. Одноимённые области перезаписывают друг друга — экспортируй их разными вызовами.
(function (argv) {
  app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
  var n = argv.length, doc = app.activeDocument;
  var range = argv[0], outDir = argv[1], scale = n > 2 ? Number(argv[2]) : 2, fmt = n > 3 ? argv[3] : 'png', ppi = n > 4 ? Number(argv[4]) : 0;
  var folder = new Folder(outDir); if (!folder.exists) folder.create();
  if (ppi) { var res = doc.rasterEffectSettings; res.resolution = ppi; doc.rasterEffectSettings = res; }
  var items = new ExportForScreensItemToExport(); items.artboards = range; items.document = false;
  var opts, type;
  if (fmt === 'jpg') { opts = new ExportForScreensOptionsJPEG(); type = ExportForScreensType.SE_JPEG100; }
  else { opts = new ExportForScreensOptionsPNG24(); opts.transparency = false; type = ExportForScreensType.SE_PNG24; }
  opts.antiAliasing = AntiAliasingMethod.ARTOPTIMIZED;
  opts.scaleType = ExportForScreensScaleType.SCALEBYFACTOR; opts.scaleTypeValue = scale;
  var t0 = new Date().getTime();
  doc.exportForScreens(folder, type, opts, items, '');
  return 'export ' + range + ' ×' + scale + ' ' + fmt + ' ' + Math.round((new Date().getTime() - t0) / 1000) + 's → ' + folder.fsName;
})(arguments);
