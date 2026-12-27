const { app, BrowserWindow } = require("electron");
app.whenReady().then(() => new BrowserWindow({ title: "page", x: 0, y: 0, width: 1000, height: 720 }).loadURL(process.argv[process.argv.length - 1]));
