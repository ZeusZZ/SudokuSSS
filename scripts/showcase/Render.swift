import SwiftUI
import AppKit

// macOS companion for the two app-specific SwiftUI product galleries.
@main struct Render {
    typealias App = ProductScreen
    static let accent = App.accent
    static let surface = App.surface

    @MainActor static func raster(_ view:some View, scale:CGFloat = 1, opaque:Bool = false) -> CGImage {
        let renderer = ImageRenderer(content:view.environment(\.colorScheme,.light).environment(\.locale,Locale(identifier:ProcessInfo.processInfo.environment["PREVIEW_LANGUAGE"] ?? "en")))
        renderer.isOpaque = opaque
        renderer.scale=scale
        return renderer.cgImage!
    }
    static func write(_ image:CGImage,_ path:String) throws {
        let file=URL(fileURLWithPath:path)
        try FileManager.default.createDirectory(at:file.deletingLastPathComponent(),withIntermediateDirectories:true)
        let rep=NSBitmapImageRep(cgImage:image)
        try rep.representation(using:path.hasSuffix("png") ? .png:.jpeg,properties:[.compressionFactor:0.90])!.write(to:file)
    }

    @MainActor static func main() throws {
        let locale = CommandLine.arguments[1]
        if locale == "--demo" || locale == "en-US" {
            for (i, name) in App.demoNames.enumerated() {
                let view = App.demo(i).frame(width: 180, height: 180)
                try write(raster(view, scale: 3), "website/assets/demo-\(name).png")
            }
            if locale == "--demo" { return }
        }
        let icon=Image(nsImage:NSImage(contentsOfFile:"App/Assets.xcassets/AppIcon.appiconset/"+App.icon)!)
            .resizable().clipShape(RoundedRectangle(cornerRadius:25))
        if locale == "en-US" {
            try write(raster(HStack(spacing:18) {
                App.vignette(0).frame(width:230,height:230)
                icon.frame(width:280,height:280)
                App.vignette(2).frame(width:230,height:230)
            }.frame(width:1920,height:823).background(surface),scale:2,opaque:true),"AppStore/creative/header.png")
            for i in 0..<4 {
                try write(raster(App.vignette(i).frame(width:200,height:200),scale:3),"website/assets/art\(i).png")
            }
        }
        let source=URL(fileURLWithPath:"website/content")
        let files=try FileManager.default.contentsOfDirectory(at:source,includingPropertiesForKeys:nil)
        for wide in [false,true] {
            let device=wide ? "iPad":"iPhone"
            let width:CGFloat=wide ? 1024:645
            let height:CGFloat=wide ? 1366:1398
            let screens = (0..<4).map { page in
                raster(App(page:page,wide:wide),scale:3)
            }
            for file in files where file.lastPathComponent == locale + ".json" {
                let code=file.deletingPathExtension().lastPathComponent
                let data=try JSONDecoder().decode(Copy.self,from:Data(contentsOf:file))
                if !wide {
                    let search=VStack(spacing:40) {
                        Text(data.hero).font(.system(size:70,weight:.bold,design:.rounded)).lineLimit(1)
                            .minimumScaleFactor(0.46).frame(width:1020).foregroundStyle(accent)
                        HStack(spacing:22) {
                            ForEach(0..<4) { i in App.vignette(i).frame(width:214,height:214) }
                        }
                    }.frame(width:1920,height:1280).background(surface)
                    try write(raster(search,scale:2),"AppStore/creative/search/\(code).jpg")
                }
                for i in 0..<4 {
                    try autoreleasepool {
                        let dark = i == 1 || i == 3
                        let ink:Color=dark ? .white:accent
                        let poster=VStack(spacing:0) {
                            HStack(spacing:12) {
                                icon.frame(width:48,height:48)
                                Text(data.name).font(.system(size:30,weight:.bold,design:.rounded))
                            }.padding(.top,52)
                            Text(data.features[i][0]).font(.system(size:wide ? 75:59,weight:.bold,design:.rounded))
                                .multilineTextAlignment(.center).lineLimit(2).minimumScaleFactor(0.51)
                                .frame(width:width-76,height:168).padding(.bottom,14)
                            Image(decorative:screens[i],scale:1).resizable().scaledToFit()
                                .frame(width:wide ? 846:530)
                                .clipShape(RoundedRectangle(cornerRadius:42))
                                .overlay(RoundedRectangle(cornerRadius:42).strokeBorder(.white.opacity(0.95),lineWidth:6))
                                .shadow(color:.black.opacity(0.18),radius:24,y:14)
                        }.foregroundStyle(ink).frame(width:width,height:height,alignment:.top)
                            .background(LinearGradient(colors:dark ? [accent,accent.opacity(0.73)]:[.white,surface],startPoint:.top,endPoint:.bottom))
                            .background(.white)
                        try write(raster(poster,scale:2),"AppStore/screenshots/\(code)/\(device)/0\(i+1).jpg")
                    }
                }
            }
        }
    }
    struct Copy: Decodable {
        let name:String
        let hero:String
        let features:[[String]]
    }
}
