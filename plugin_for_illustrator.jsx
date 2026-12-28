//@target illustrator
// Техпак — слои: собирает документ Illustrator со слоями из «PDF для слоёв» техпак-генератора
// и сохраняет его в .ai рядом с PDF.
//
// Почему скрипт: Illustrator открывает любой PDF в один слой, свои слои он создаёт только сам.
// В PDF для слоёв каждая страница — один слой, страницы снизу вверх (LAYERS в techpack/pdf/sheet.py).
//
// Запуск: Файл → Сценарии → Другой сценарий… (⌘F12), выбрать этот файл, затем скачанный PDF.
// Строки с кириллицей записаны через \uXXXX: ExtendScript без BOM может прочитать UTF-8 неверно.

(function () {
    var MARKER = "techpack-layers-v1";
    var LAYERS = ["\u0428\u0430\u0431\u043b\u043e\u043d \u0438 \u043c\u0430\u043a\u0435\u0442", "\u0429\u0438\u0442 \u0422-\u0411\u0430\u043d\u043a\u0430", "\u0420\u0430\u0437\u043c\u0435\u0440\u044b \u0438 \u043f\u043e\u0434\u043f\u0438\u0441\u0438"];

    function isPdf(f) {
        return f instanceof Folder || /\.pdf$/i.test(f.name);
    }

    function readAll(file) {
        file.encoding = "BINARY";
        if (!file.open("r")) {
            throw new Error("\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u043f\u0440\u043e\u0447\u0438\u0442\u0430\u0442\u044c \u0444\u0430\u0439\u043b " + file.fsName);
        }
        try {
            return file.read();
        } finally {
            file.close();
        }
    }

    // Illustrator не откроет повторно уже открытый файл, поэтому каждая страница — из своей копии.
    function openPage(file, page, temps) {
        var copy = new File(Folder.temp.fsName + "/techpack-layer-" + page + "-" + new Date().getTime() + ".pdf");
        if (!file.copy(copy.fsName)) {
            throw new Error("\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043a\u043e\u043f\u0438\u0440\u043e\u0432\u0430\u0442\u044c PDF \u0432\u043e \u0432\u0440\u0435\u043c\u0435\u043d\u043d\u0443\u044e \u043f\u0430\u043f\u043a\u0443");
        }
        temps.push(copy);
        app.preferences.PDFFileOptions.pageToOpen = page;
        return app.open(copy);
    }

    function moveContent(src, layer) {
        for (var l = 0; l < src.layers.length; l++) {
            var items = src.layers[l].pageItems;
            // pageItems[0] — верхний объект; PLACEATEND сохраняет порядок наложения
            for (var i = 0; i < items.length; i++) {
                items[i].duplicate(layer, ElementPlacement.PLACEATEND);
            }
        }
    }

    function aiFileFor(pdf) {
        var name = decodeURI(pdf.name).replace(/\.pdf$/i, "").replace(/_\u0441\u043b\u043e\u0438$/, "");
        return new File(pdf.parent.fsName + "/" + name + ".ai");
    }

    var file = File.openDialog("\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 PDF \u0434\u043b\u044f \u0441\u043b\u043e\u0451\u0432 (\u0422\u0435\u0445\u043f\u0430\u043a_\u2026_\u0441\u043b\u043e\u0438.pdf)",
        $.os.indexOf("Windows") >= 0 ? "PDF:*.pdf" : isPdf);
    if (!file) {
        return;
    }
    var content;
    try {
        content = readAll(file);
    } catch (e) {
        alert(e.message);
        return;
    }
    if (content.indexOf(MARKER) < 0) {
        alert("\u042d\u0442\u043e \u043d\u0435 PDF \u0434\u043b\u044f \u0441\u043b\u043e\u0451\u0432. \u0421\u043a\u0430\u0447\u0430\u0439\u0442\u0435 \u0435\u0433\u043e \u043a\u043d\u043e\u043f\u043a\u043e\u0439 \u00ab\u0421\u043a\u0430\u0447\u0430\u0442\u044c \u0434\u043b\u044f Illustrator (\u0441\u043b\u043e\u0438)\u00bb.");
        return;
    }

    var savedPage = app.preferences.PDFFileOptions.pageToOpen;
    var savedLevel = app.userInteractionLevel;
    var temps = [];
    var target = null;
    var src = null;
    try {
        app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;
        target = openPage(file, 1, temps);
        target.layers[0].name = LAYERS[0];
        for (var p = 1; p < LAYERS.length; p++) {
            src = openPage(file, p + 1, temps);
            var layer = target.layers.add();  // новый слой встаёт сверху
            layer.name = LAYERS[p];
            moveContent(src, layer);
            src.close(SaveOptions.DONOTSAVECHANGES);
            src = null;
        }
        app.activeDocument = target;
        app.userInteractionLevel = savedLevel;

        var ai = aiFileFor(file);
        if (ai.exists && !confirm("\u0424\u0430\u0439\u043b " + decodeURI(ai.name) + " \u0443\u0436\u0435 \u0435\u0441\u0442\u044c. \u0417\u0430\u043c\u0435\u043d\u0438\u0442\u044c?")) {
            temps.shift();  // документ открыт из этой копии: не удаляем, пока он не сохранён в другое место
            alert("\u0421\u043b\u043e\u0438 \u0441\u043e\u0431\u0440\u0430\u043d\u044b, \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442 \u043d\u0435 \u0441\u043e\u0445\u0440\u0430\u043d\u0451\u043d. \u0421\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u0435 \u0435\u0433\u043e \u0447\u0435\u0440\u0435\u0437 \u00ab\u0424\u0430\u0439\u043b \u2192 \u0421\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u044c \u043a\u0430\u043a\u2026\u00bb.");
            return;
        }
        target.saveAs(ai, new IllustratorSaveOptions());
        alert("\u0413\u043e\u0442\u043e\u0432\u043e: " + ai.fsName);
    } catch (e) {
        if (src !== null) {
            src.close(SaveOptions.DONOTSAVECHANGES);
        }
        alert("\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043e\u0431\u0440\u0430\u0442\u044c \u0441\u043b\u043e\u0438: " + e.message);
    } finally {
        app.preferences.PDFFileOptions.pageToOpen = savedPage;
        app.userInteractionLevel = savedLevel;
        for (var t = 0; t < temps.length; t++) {
            temps[t].remove();
        }
    }
})();
