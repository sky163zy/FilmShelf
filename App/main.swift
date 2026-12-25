import AppKit
let app=NSApplication.shared
let delegate=FilmApp()
app.delegate=delegate
app.setActivationPolicy(.regular)
app.run()
