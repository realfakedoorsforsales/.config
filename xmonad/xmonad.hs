-- xmonad.hs: a light config.
-- Bar: xmobar (~/.config/xmobar/xmobarrc). Helper scripts: ~/.local/bin/xm-*.
-- In the repo: xmonad/xmonad.hs, xmonad/xmobar/, xmonad/bin/.
-- Keys: Alt (mod) for windows and system, Super+letter starts programs,
-- Super alone shows all workspaces.
-- Every shortcut: hold Alt+/.

import XMonad
import XMonad.Actions.CycleWS (Direction1D (Next, Prev), WSType, ignoringWSs, moveTo, shiftTo, toggleWS')
import XMonad.Hooks.EwmhDesktops (addEwmhWorkspaceSort, ewmh, ewmhFullscreen, setEwmhFullscreenHooks)
import XMonad.Hooks.ManageDocks (avoidStruts, checkDock, docks)
import XMonad.Hooks.ManageHelpers (doCenterFloat, doFullFloat, doSink, isDialog, isFullscreen, isInProperty)
import XMonad.Hooks.StatusBar (statusBarProp, withSB)
import XMonad.Hooks.StatusBar.PP
import XMonad.Layout.LayoutModifier (LayoutModifier (..), ModifiedLayout (..))
import XMonad.Layout.NoBorders (Ambiguity (OnlyScreenFloat), lessBorders)
import XMonad.Layout.Renamed (Rename (CutWordsLeft, Replace), renamed)
import XMonad.Layout.ResizableTile (MirrorResize (MirrorExpand, MirrorShrink), ResizableTall (..))
import XMonad.Layout.Spacing (Border (..), spacingRaw)
import XMonad.Util.ClickableWorkspaces (clickablePP)
import XMonad.Util.EZConfig (mkNamedKeymap)
import XMonad.Util.Hacks (trayerAboveXmobarEventHook, trayerPaddingXmobarEventHook)
import XMonad.Util.NamedActions
import XMonad.Util.NamedScratchpad
import XMonad.Util.WorkspaceCompare (filterOutWs)
import XMonad.Util.SpawnOnce (spawnOnce)

import qualified XMonad.StackSet as W
import qualified XMonad.Util.ExtensibleState as XS
import qualified Data.Map as M
import qualified Data.Set as S
import Control.Monad (filterM, forM_, unless, when)
import Data.Char (toLower, toUpper)
import Data.List (find, isPrefixOf, isSuffixOf)
import Data.Maybe (fromMaybe, listToMaybe)
import Data.Monoid (All (..))
import System.Directory (doesFileExist, removeFile, renameFile)
import System.Environment (lookupEnv)
import System.Exit (exitSuccess)

------------------------------------------------------------------------
-- Theme: black, white and the Haskell logo purples

cWhite, cGrey, cBorder, cFocus, cPurpleDark, cPurple, cPurpleLight, cRed :: String
cWhite       = "#ffffff"
cGrey        = "#666666"
cBorder      = "#3b3b3b"   -- inactive window border
cFocus       = "#c678dd"   -- focused window border: bright, stands out
cPurpleDark  = "#453a62"
cPurple      = "#5e5086"
cPurpleLight = "#8f4e8b"
cRed         = "#ff7b72"

myTerminal :: String
myTerminal = "terminator"

myWorkspaces :: [String]
myWorkspaces = map show [1 .. 9 :: Int]

------------------------------------------------------------------------
-- Keys. Every binding has a description, which builds the cheat sheet.

myKeys :: XConfig Layout -> [((KeyMask, KeySym), NamedAction)]
myKeys c = keymap
  where
    -- one binding at a time keeps their order here (mkNamedKeymap sorts a list)
    section heading ks = subtitle heading : concatMap (mkNamedKeymap c . pure) ks
    run name cmd = addName name (spawn cmd)
    -- Keys next to each other with the same description share one line in
    -- the help window ("Previous / next wallpaper": Super + [ ]).

    keymap =
      section "Keyboard"
        [ ("M-/",        cheatSheet keymap)
        , ("M4-<Space>", run "Keyboard layout, last used first" "xm-kbd next")
        ]

      ^++^ section "Programs"
        -- programs: install.sh puts yours here (PROGRAMS in config/settings)
        [ ("M4-t", run "Telegram"                  "telegram-desktop")
        , ("M4-c", run "Claude"                    "xm-claude")
        , ("M4-w", run "LibreWolf"                 "librewolf")
        , ("M4-f", run "Files"                     "nautilus")
        -- end of programs
        , ("M4-s", run "Wallpaper picker"          "xm-wallpaper pick")
        , ("M4-[", run "Previous / next wallpaper" "xm-wallpaper prev")
        , ("M4-]", run "Previous / next wallpaper" "xm-wallpaper next")
        ]

      ^++^ section "Session"
        [ ("<XF86PowerOff>", run "Session menu"    "xm-session")
        , ("M-l",   run "Lock screen"              "xm-lock now")
        , ("M-z",   run "Dim screen on/off"        "xm-dim toggle")
        , ("M-p",   run "Run a program"            "xm-dmenu run")
        , ("M-S-<Return>", run "Terminal" myTerminal)
        , ("M-S-c", addName "Close window"         kill)
        , ("M-q",   run "Restart xmonad / log out"
                      "xmonad --recompile && xmonad --restart || xm-notify -u critical xmonad 'Recompile failed' 'Run xmonad --recompile in a terminal'")
        -- the session menu's log out: ending only xmonad left xm-events and
        -- the Wi-Fi agent running, and their locks kept the next login's out
        , ("M-S-q", run "Restart xmonad / log out" "xm-splash goodbye logout")
        ]

      ^++^ section "Tools"
        [ ("M-`",   addName "Drop-down terminal"   (namedScratchpadAction scratchpads "terminal"))
        , ("M-v",   run "Clipboard history"        "copyq menu")
        , ("M-S-`", run "Last pop-up / close all"  "dunstctl history-pop")
        , ("M-C-`", run "Last pop-up / close all"  "dunstctl close-all")
        , ("M-a",   run "Go to the last pop-up's program" "xm-popjump")
        , ("M-S-d", run "Display layout"           "xm-display")
        , ("M-S-z", run "Night light on/off"       "xm-nightlight toggle")
        , ("M-C-z", addName "Night light: warmth and hours" (toggleWindow "xm-nightlight-panel" (spawn "xm-nightlight-panel --key")))
        , ("M-C-t", addName "Theme: the desktop's colours" (toggleWindow "xm-theme-panel" (spawn "xm-theme-panel --key")))
        , ("M-S-p", run "Next power profile"       "xm-power cycle")
        , ("M-S-n", run "Do not disturb on/off"    "xm-dnd toggle")
        , ("M-S-a", run "Keep awake on/off"        "xm-dim awake")
        , ("M-C-/", addName "Net panel: who talks to whom" (toggleWindow "xm-netwatch" (spawn "xm-netwatch --key")))
        ]

      ^++^ section "Windows"
        [ ("M-<Tab>",    addName "Next / previous window" (tabTo W.focusDown))
        , ("M-S-<Tab>",  addName "Next / previous window" (tabTo W.focusUp))
        , ("M-<Return>", addName "Swap with the main one" (windows W.swapMaster))
        , ("M-t",        addName "Tile a floating window" (withFocused (windows . W.sink)))
        ]

      ^++^ section "Layout"
        [ ("M-<Space>",   addName "Next layout / reset"       (layoutZoom (sendMessage NextLayout)))
        , ("M-S-<Space>", addName "Next layout / reset"       (layoutZoom (setLayout (layoutHook c))))
        , ("M-[",         addName "Main area narrower / wider" (sendMessage Shrink))
        , ("M-]",         addName "Main area narrower / wider" (sendMessage Expand))
        , ("M-;",         addName "Window shorter / taller"   (sendMessage MirrorShrink))
        , ("M-'",         addName "Window shorter / taller"   (sendMessage MirrorExpand))
        , ("M-,",         addName "More / fewer in main area" (sendMessage (IncMasterN 1)))
        , ("M-.",         addName "More / fewer in main area" (sendMessage (IncMasterN (-1))))
        , ("M-b",         run "Bar and tray on/off"           "xm-bar toggle")
        , ("M-n",         addName "Refresh window sizes"      refresh)
        ]

      ^++^ section "Workspaces"
          -- a tap of Super alone: pressing it does nothing yet (Super+letter
          -- may follow), superTap opens the overview as it comes up
        [ ("<Super_L>",     addName "All of them, in small"         (pure ()))
        , ("M-C-<Up>",      addName "Back to the last one"          (toggleWS' [scratchpadWorkspaceTag]))
        , ("M-C-<Left>",    addName "Previous / next workspace"     (moveTo Prev real))
        , ("M-C-<Right>",   addName "Previous / next workspace"     (moveTo Next real))
        , ("M-C-S-<Left>",  addName "Same, taking the window"      (shiftTo Prev real >> moveTo Prev real))
        , ("M-C-S-<Right>", addName "Same, taking the window"      (shiftTo Next real >> moveTo Next real))
        ]

      ^++^ section "Monitors"
        (  [ ("M-" ++ k,   addName "Focus monitor 1 / 2 / 3"        (onScreen i W.view))  | (k, i) <- screenKeys ]
        ++ [ ("M-S-" ++ k, addName "Move the window to 1 / 2 / 3"   (onScreen i W.shift)) | (k, i) <- screenKeys ]
        )

      ^++^ section "Sound and light"
        [ ("<XF86AudioMute>",         run "Mute"                     "xm-volume mute")
        , ("<XF86AudioLowerVolume>",  run "Volume down / up"         "xm-volume down")
        , ("<XF86AudioRaiseVolume>",  run "Volume down / up"         "xm-volume up")
        , ("<XF86MonBrightnessDown>", run "Brightness down / up"     "xm-brightness down")
        , ("<XF86MonBrightnessUp>",   run "Brightness down / up"     "xm-brightness up")
        , ("<XF86AudioMicMute>",      run "Microphone mute"          "xm-volume mic")
        , ("<XF86AudioPlay>",         run "Play / pause"             "xm-media play-pause")
        , ("<XF86AudioPrev>",         run "Previous / next track"    "xm-media previous")
        , ("<XF86AudioNext>",         run "Previous / next track"    "xm-media next")
        ]

      ^++^ section "Screenshots"
        [ ("<Print>",   run "Area: annotate, copy, save" "xm-screenshot gui")
        , ("S-<Print>", run "Whole desktop"              "xm-screenshot full")
        , ("C-<Print>", run "Monitor under the mouse"    "xm-screenshot screen")
        ]

    screenKeys = zip ["w", "e", "r"] [0 :: Int ..]
    -- 1..9, not "NSP": the drop-down terminal hides there once Alt+` puts it
    -- away, and stepping onto it showed the terminal tiled (Shift: lost a window)
    real = ignoringWSs [scratchpadWorkspaceTag] :: WSType
    onScreen i f = screenWorkspace (S i) >>= flip whenJust (windows . f)

-- The help window: Alt+/ opens it, Alt+/ again closes it (Ctrl+Shift+/
-- clashed with Claude's own shortcuts).
cheatSheet :: [((KeyMask, KeySym), NamedAction)] -> NamedAction
cheatSheet ks = addName "These shortcuts" $
  toggleWindow "xm-keys" (showSheet "xm-keys-hold --key" ks)

-- A window one key opens and the same key closes (the help window, the net
-- panel, the night light, the theme). Not open: run start. Open here: mark it _XM_TOGGLE and it closes
-- itself, but only on a new press: holding the keys repeats the press ~25
-- times a second, and the window ignores repeats of the press that opened
-- it. Marking instead of starting the program again keeps repeats cheap
-- (each one started the viewer: 85% CPU while held). Open on another
-- workspace: brought here, fading in as when it opens.
toggleWindow :: String -> X () -> X ()
toggleWindow res start = do
  ws <- gets windowset
  open <- filterM (runQuery (resource =? res)) (W.allWindows ws)
  case open of
    [] -> start
    w : _
      | w `elem` W.index ws -> withDisplay $ \d -> do
          mark <- getAtom "_XM_TOGGLE"
          io $ changeProperty32 d w mark cARDINAL propModeReplace [1]
      | otherwise -> withDisplay $ \d -> do
          -- hidden till redrawn, then faded in (xm-loading); not when it
          -- was in view on another monitor: drawn already, it stays mapped,
          -- and nothing would fade it in (it stayed invisible)
          let inView = w `elem` concatMap (W.integrate' . W.stack . W.workspace) (W.visible ws)
          unless inView (markWindow Glass w)
          -- holding the keys that brought it: their repeats aren't a new
          -- press to close it (the window disarms till the keys come up)
          brought <- getAtom "_XM_BROUGHT"
          io $ changeProperty32 d w brought cARDINAL propModeReplace [1]
          windows (W.focusWindow w . W.shiftWin (W.currentTag ws) w)

-- Super on its own: pressed and let go within tapTime with no other key in
-- between opens the overview of all workspaces (xm-overview), or closes it.
-- Binding Super_L in myKeys has X send xmonad every key while it is down,
-- its release too, so Super+letter still works and still isn't a tap.
newtype SuperDown = SuperDown (Maybe Time)
instance ExtensionClass SuperDown where
  initialValue = SuperDown Nothing

tapTime :: Time
tapTime = 400   -- ms; held longer you were about to press something

superTap :: Event -> X All
superTap KeyEvent { ev_event_type = t, ev_keycode = code, ev_time = now } = do
  sym <- withDisplay $ \d -> io (keycodeToKeysym d code 0)
  SuperDown since <- XS.get
  case () of
    _ | t == keyPress -> XS.put (SuperDown (if sym == xK_Super_L then Just now else Nothing))
      | sym == xK_Super_L -> do
          XS.put (SuperDown Nothing)
          when (maybe False (\pressed -> now - pressed < tapTime) since) $
            toggleWindow "xm-overview" (spawn "xm-overview")
      | otherwise -> pure ()
  pure (All True)
superTap _ = pure (All True)

-- While the overview is open the mouse passing over another window doesn't
-- take the focus from it: its arrow keys would stop working. A click does.
keepOverview :: Event -> X All
keepOverview CrossingEvent { ev_window = w, ev_event_type = t } | t == enterNotify = do
  focused <- gets (W.peek . windowset)
  case focused of
    Just f | f /= w -> All . not <$> runQuery (resource =? "xm-overview") f
    _               -> pure (All True)
keepOverview _ = pure (All True)

-- Flameshot takes the keyboard itself, past xmonad (override-redirect). As it
-- closes X gives the focus to the root, and the keys went to whatever lay
-- under the mouse: Escape no longer closed the overview after a screenshot of
-- it. When such a window goes and leaves the focus with nobody (0: none,
-- 1: PointerRoot), the focused window has it back.
focusBack :: Event -> X All
focusBack UnmapEvent { ev_window = w } = do
  ws <- gets windowset
  unless (W.member w ws) $ whenJust (W.peek ws) $ \f -> do
    root <- asks theRoot
    (holder, _) <- withDisplay (io . getInputFocus)
    when (holder `elem` [root, 0, 1]) $ setFocusX f
  pure (All True)
focusBack _ = pure (All True)

-- Writes the cheat sheet to a file and opens it with the given viewer.
showSheet :: String -> [((KeyMask, KeySym), NamedAction)] -> X ()
showSheet viewer ks = do
  dir <- io $ fromMaybe "/tmp" <$> lookupEnv "XDG_RUNTIME_DIR"
  let file = dir ++ "/xmonad-keys.txt"
  io $ writeFile file (unlines (map pretty (sheetLines ks)))
  spawn (viewer ++ " " ++ file)
  where
    -- "M1-S-c   Close window" -> "Alt+Shift+c            Close window"
    pretty line
      | null line || take 2 line == ">>" = line
      | otherwise = let (k, rest) = break (== ' ') line
                    in padTo 24 (keyName k) ++ dropWhile (== ' ') rest
    padTo n str = str ++ replicate (n - length str) ' '
    keyName ('M':'4':'-':r) = "Super+" ++ keyName r
    keyName ('M':'1':'-':r) = "Alt+"   ++ keyName r
    keyName ('S':'-':r)     = "Shift+" ++ keyName r
    keyName ('C':'-':r)     = "Ctrl+"  ++ keyName r
    keyName k               = k

-- The first login after install.sh's questions: the help window opens by
-- itself, once (they leave the file it looks for).
firstLogin :: X ()
firstLogin = do
  home <- io $ fromMaybe "" <$> lookupEnv "HOME"
  let mark = home ++ "/.local/state/xm-first-login"
  first <- io $ doesFileExist mark
  when first $ do
    io $ removeFile mark
    c <- asks config
    showSheet (afterWelcome ++ "sleep 1; exec xm-keys-hold") (myKeys c)

-- The cheat sheet's lines: the keys (showKm), and after the workspace keys
-- the touchpad's three-finger swipe (xm-gestures), which isn't a key: its
-- names are drawn by KEYCAPS in xm-keys-hold. Fingers to the right: back.
sheetLines :: [((KeyMask, KeySym), NamedAction)] -> [String]
sheetLines = go . showKm
  where
    go (h : rest)
      | "Workspaces:" `isSuffixOf` h = let (ws, more) = break heading rest in h : ws ++ swipes ++ more
      | otherwise = h : go rest
    go [] = []
    heading = isPrefixOf ">>" . dropWhile (== '\n')
    swipes = [k ++ "  Previous / next, 3 fingers" | k <- ["<SwipeRight>", "<SwipeLeft>"]]

------------------------------------------------------------------------
-- Drop-down terminal (Alt+`): a floating Terminator over any workspace.

scratchpads :: [NamedScratchpad]
scratchpads =
  [ NS "terminal" "terminator -u -r scratchpad -T scratchpad"
       (role =? "scratchpad")
       (customFloating (W.RationalRect 0.15 0.08 0.7 0.6))
  ]

------------------------------------------------------------------------
-- Layouts: tall, wide, full. Windows tile by default, always with a border
-- and a 6 px gap around every window and along the screen edge, even when
-- a window is alone. Only real fullscreen windows (video) lose the border.

myLayout = avoidStruts . lessBorders OnlyScreenFloat . hideBehindFullscreen . gaps $ tall ||| wide ||| full
  where
    -- hideBehindFullscreen goes inside lessBorders, which must still run to
    -- take the border off the fullscreen window
    -- the gaps add "Spacing" before the layout name; drop it for the bar
    gaps  = renamed [CutWordsLeft 1] . spacingRaw False (Border 6 6 6 6) True (Border 6 6 6 6) True
    -- resizable: Alt+[ ] change the width, Alt+; ' the focused window's height
    tiled = ResizableTall 1 (3 / 100) (1 / 2) []
    tall  = renamed [Replace "[]="] tiled
    wide  = renamed [Replace "TTT"] (Mirror tiled)
    full  = renamed [Replace "[ ]"] Full

-- Changing or resetting the layout zooms like a workspace switch: the tiled
-- windows here are marked _XM_LAYOUT just before the layout moves them, and
-- picom grows a marked window from 96% to full size where it lands, frosted
-- till it has redrawn (picom.conf, rules). The mark goes once that 0.2 s is
-- over: a tile changing size later (a window opening, Alt+[ ]) jumps at
-- once, as always.
-- Marked in the same stream of X requests as the moves, so picom sees the
-- mark first.
layoutZoom :: X () -> X ()
layoutZoom change = do
  ws <- gets windowset
  let tiled = filter (`M.notMember` W.floating ws) (W.index ws)
  unless (null tiled) $ withDisplay $ \d -> do
    mark <- getAtom "_XM_LAYOUT"
    io $ mapM_ (\w -> changeProperty32 d w mark cARDINAL propModeReplace [1]) tiled
  change
  unless (null tiled) $
    spawn ("sleep " ++ layoutZoomSeconds ++ "; for w in " ++ unwords (map show tiled)
           ++ "; do xprop -id \"$w\" -remove _XM_LAYOUT; done 2>/dev/null")

layoutZoomSeconds :: String
layoutZoomSeconds = "0.4"   -- the zoom and frost (0.2 s) and room for picom's next frame

-- Jumping to a window: a click on a pop-up has its program ask for the focus
-- (_NET_ACTIVE_WINDOW). The window grows from 85% to full size, so you see
-- where you landed: marked _XM_JUMP for picom's rule. picom must have seen the
-- mark a frame before what starts the zoom (both at once: no zoom), so the
-- focus moves 0.04 s later, when _XM_JUMP_GO is set. On another workspace,
-- showing the window starts the zoom; already in view, nothing else about it
-- changes, so its opacity goes to 0.999 (looks the same, not in frost.glsl's
-- band), which does. Alt+A sets the two marks itself (xm-popjump). ewmh moves
-- the focus as always to a window still opening (its opacity is the frost),
-- and does nothing for the one you are in.
jumpZoom :: Event -> X All
jumpZoom ClientMessageEvent { ev_window = w, ev_message_type = t } = do
  activate <- getAtom "_NET_ACTIVE_WINDOW"
  ws <- gets windowset
  if t /= activate || not (W.member w ws) || W.peek ws == Just w then pure (All True) else
    withDisplay $ \d -> do
      loading <- getAtom "_XM_LOADING"
      opening <- io $ getWindowProperty32 d loading w
      if opening /= Nothing then pure (All True) else jump 1 w w >> pure (All False)
jumpZoom PropertyEvent { ev_window = w, ev_atom = a, ev_propstate = change } = do
  go <- getAtom "_XM_JUMP_GO"
  here <- gets (W.member w . windowset)
  when (a == go && change == propertyNewValue && here) $ do
    withDisplay $ \d -> do
      opacity <- getAtom "_NET_WM_WINDOW_OPACITY"
      mark <- getAtom "_XM_JUMP"
      growing <- io $ getWindowProperty32 d mark w
      when (growing == Just [1]) $
        io $ changeProperty32 d w opacity cARDINAL propModeReplace [4290672328]
    windows (W.focusWindow w)
    spawn ("sleep " ++ jumpZoomSeconds ++ "; xprop -id " ++ show w
           ++ " -remove _NET_WM_WINDOW_OPACITY -remove _XM_JUMP -remove _XM_JUMP_GO 2>/dev/null")
  pure (All True)
  where propertyNewValue = 0
jumpZoom _ = pure (All True)

-- Marks a window for picom, then goes to `to` (itself, or the video).
jump :: Int -> Window -> Window -> X ()
jump kind marked to = withDisplay $ \d -> do
  mark <- getAtom "_XM_JUMP"
  io $ changeProperty32 d marked mark cARDINAL propModeReplace [fromIntegral kind]
  spawn ("sleep 0.04; xprop -id " ++ show to ++ " -f _XM_JUMP_GO 32c -set _XM_JUMP_GO 1"
         ++ if marked == to then "" else
              "; sleep " ++ jumpZoomSeconds ++ "; xprop -id " ++ show marked ++ " -remove _XM_JUMP 2>/dev/null")

-- Alt+Tab. With a fullscreen video here, the window you go to grows over it
-- like any jump, and going back to the video it shrinks away over it (mark 2;
-- marked only here, so a workspace switch or a program closing doesn't).
-- See overFullscreen.
tabTo :: (WindowSet -> WindowSet) -> X ()
tabTo move = do
  ws <- gets windowset
  case (W.peek ws, W.peek (move ws)) of
    (Just from, Just to) | from /= to && any (fillsScreen ws) (W.index ws) ->
      if fillsScreen ws to then jump 2 from to else jump 1 to to
    _ -> windows move

jumpZoomSeconds :: String
jumpZoomSeconds = "0.4"   -- the zoom (0.25 s) and room for picom's next frame

-- While a workspace has a fullscreen window (video), its tiled windows are
-- hidden instead of lying under it (floating windows always stay above tiled
-- ones, so they could not be seen anyway). xmonad unmaps a workspace's
-- windows when you leave it and maps them when you come back, and the
-- browser repaints a plain tab faster than a fullscreen video: for a frame
-- or two the window underneath showed through (a private-window video
-- flashed the normal LibreWolf window on every switch back).
-- Only the one you go to (Alt+Tab) shows, in its usual place over the video
-- (overFullscreen puts it on top); back on the video, it hides again.
data HideBehindFullscreen a = HideBehindFullscreen deriving (Show, Read)

instance LayoutModifier HideBehindFullscreen Window where
  modifyLayout _ wsp rect = do
    ws <- gets windowset
    let thisWs  = find ((== W.tag wsp) . W.tag) (W.workspaces ws)
        windowsHere = maybe [] (W.integrate' . W.stack) thisWs   -- floating ones too
        tiled = W.integrate' (W.stack wsp)
        front = maybe [] (\st -> [W.focus st | W.focus st `elem` tiled]) (thisWs >>= W.stack)
    if any (fillsScreen ws) windowsHere
      then do
        mapM_ hideStale (filter (`notElem` front) tiled)
        -- a tiled window not returned here isn't shown: xmonad unmaps it
        if null front then pure ([], Nothing) else do
          (places, new) <- runLayout wsp rect
          pure (filter ((`elem` front) . fst) places, new)
      else runLayout wsp rect
    where
      -- After a restart xmonad counts no window as mapped, and its `hide`
      -- skips windows it thinks are unmapped, so these stayed on screen
      -- (even on other workspaces). Count them as mapped, then hide them.
      hideStale w = do
        known <- gets (S.member w . mapped)
        unless known $ do
          wa <- catchX (Just <$> withDisplay (\d -> io (getWindowAttributes d w))) (pure Nothing)
          when (maybe False ((/= waIsUnmapped) . wa_map_state) wa) $ do
            modify (\st -> st { mapped = S.insert w (mapped st) })
            hide w

hideBehindFullscreen :: l Window -> ModifiedLayout HideBehindFullscreen l Window
hideBehindFullscreen = ModifiedLayout HideBehindFullscreen

fillsScreen :: WindowSet -> Window -> Bool
fillsScreen ws w = M.lookup w (W.floating ws) == Just (W.RationalRect 0 0 1 1)

-- On a workspace with a fullscreen window the focused one is in front: the
-- window you went to over the video, or the video over all of them. (xmonad
-- itself keeps floating windows, the video too, above tiled ones.) The
-- others go under it instead of it being raised: raised, it would cover the
-- pop-ups. After every change (logHook), as xmonad stacks them anew each time.
overFullscreen :: X ()
overFullscreen = withWindowSet $ \ws -> withDisplay $ \d ->
  forM_ (map W.workspace (W.current ws : W.visible ws)) $ \wk ->
    whenJust (W.stack wk) $ \st -> do
      let others = W.up st ++ W.down st
      when (any (fillsScreen ws) (W.integrate st)) $
        io $ restackWindows d (W.focus st : filter (`M.member` W.floating ws) others)

-- Moving the mouse over what shows of the video doesn't go to it: the
-- window over it would vanish. A click on it or Alt+Tab does.
keepOverFullscreen :: Event -> X All
keepOverFullscreen CrossingEvent { ev_window = w, ev_event_type = t } | t == enterNotify = do
  ws <- gets windowset
  let away = any (maybe False (\st -> w /= W.focus st && w `elem` W.integrate st) . W.stack) (W.workspaces ws)
  pure (All (not (fillsScreen ws w && away)))
keepOverFullscreen _ = pure (All True)

------------------------------------------------------------------------
-- Windows that float

-- Terminator can't set its window class, but it can set the window role (-r).
role :: Query String
role = stringProperty "WM_WINDOW_ROLE"

-- Frosted placeholder: a new window is marked _XM_LOADING and starts as
-- plain frost (picom's frost.glsl); once its program has drawn all of it, the
-- program shows blurred under the frost, until xm-loading sees it drawn and
-- fades the frost away. (Plain first: LibreWolf draws itself at its old size
-- in a corner, then full size; blurred, that was a jerky zoom.) Only while
-- xm-loading runs (it owns _XM_LOADING_WATCHER): nothing can stay frosted.
-- The bar and the tray get a pane instead as they open (login, Alt+B): hidden
-- (opacity 0) until drawn, then xm-loading plays their closing puff backwards.
-- They are nearly black, and the light frost over that was grey. Only as they open,
-- but not when fullscreen video gives them back: those are the same windows,
-- already marked _XM_SHOWN, and come back sharp like the windows xmonad hid
-- behind the video. The help window, the net panel, the night light and the theme are glass
-- (see-through, blurred behind): frost is opaque and light, so they are
-- marked 2 and hidden instead (opacity 0), and xm-loading fades them in once
-- GTK has drawn them: no empty bordered frame while they start.
markLoading :: ManageHook
markLoading = do
  w <- ask
  dock <- checkDock
  glass <- resource =? "xm-keys" <||> resource =? "xm-netwatch" <||> resource =? "xm-overview"
           <||> resource =? "xm-nightlight-panel" <||> resource =? "xm-theme-panel"
  shown <- liftX (alreadyShown w)
  program <- role =? "btop"
  page <- className =? "com.anthropic.Claude" <&&> not <$> (isDialog <||> skipsTaskbar)
  liftX $ unless shown $ if dock then firstShow w (markWindow Bar w) else
    markWindow (if glass then Glass else if program then Program else if page then Page else Cover) w
  idHook
  where
    -- its small helper windows have no page to wait for
    skipsTaskbar = isInProperty "_NET_WM_STATE" "_NET_WM_STATE_SKIP_TASKBAR"

-- Mapped before xmonad managed it: opened while xmonad restarted (Alt+Q),
-- drawn already. xm-loading saw it map with no mark and won't watch it, so
-- a mark now stayed for good (frosted, or a glass window invisible).
alreadyShown :: Window -> X Bool
alreadyShown w = withDisplay $ \d ->
  catchX (io $ (== waIsViewable) . wa_map_state <$> getWindowAttributes d w) (pure False)

-- A new window goes under the pop-ups already up, before it is shown. dunst
-- goes back on top when a window is created, but some programs raise theirs
-- again as they show it, and it covered the pop-up. xmonad leaves the topmost
-- window where it is and stacks the others under it, so they stay below.
underPopUps :: ManageHook
underPopUps = do
  w <- ask
  liftX $ withDisplay $ \d -> do
    kind <- getAtom "_NET_WM_WINDOW_TYPE"
    popUp <- getAtom "_NET_WM_WINDOW_TYPE_NOTIFICATION"
    root <- asks theRoot
    (_, _, bottomUp) <- io (queryTree d root)
    let up p = catchX (io $ do
          a <- getWindowAttributes d p
          if not (wa_override_redirect a) || wa_map_state a /= waIsViewable then pure False else
            maybe False (fromIntegral popUp `elem`) <$> getWindowProperty32 d kind p) (pure False)
    popUps <- filterM up (filter (/= w) bottomUp)
    whenJust (listToMaybe popUps) $ \p -> io (restackWindows d [p, w])   -- under the lowest
  idHook

-- Runs the action the first time a window is shown, marking it _XM_SHOWN.
firstShow :: Window -> X () -> X ()
firstShow w act = withDisplay $ \d -> do
  shown <- getAtom "_XM_SHOWN"
  seen <- io $ getWindowProperty32 d shown w
  when (seen == Nothing) $ do
    io $ changeProperty32 d w shown cARDINAL propModeReplace [1]
    act

-- The mark itself (also for a glass window toggleWindow brings over from
-- another workspace: unmapped, X kept none of its picture, so it fades in
-- again instead of showing its border before GTK redraws it).
-- Program: a terminal opened for one program (the bar's btop, by its role):
-- the terminal draws itself empty at once, and btop up to 1.7 s later (it
-- wakes the NVIDIA card), so the frost waits for the program's own drawing.
-- Page: Claude, whose window is empty for seconds before its page comes.
data Veil = Bar | Glass | Cover | Program | Page

markWindow :: Veil -> Window -> X ()
markWindow veil w = withDisplay $ \d -> do
  puffs <- watcherRuns
  when puffs $ do
    mark <- getAtom "_XM_LOADING"
    opacity <- getAtom "_NET_WM_WINDOW_OPACITY"
    io $ changeProperty32 d w mark cARDINAL propModeReplace [kind]
    -- picom follows this one live (not _XM_LOADING): in frost.glsl 0.896 of
    -- 0xffffffff is plain frost; from there xm-loading takes it on (0.90 to
    -- 0.99: frosted, the program showing blurred, still opaque)
    io $ changeProperty32 d w opacity cARDINAL propModeReplace [opacityOf]
  where
    (kind, opacityOf) = case veil of
      Bar -> (1, 0)
      Glass -> (2, 0)
      Cover -> (3, 3848290696)
      Program -> (4, 3848290696)
      Page -> (5, 3848290696)

myManageHook :: ManageHook
myManageHook = composeAll
  [ isDialog                 --> doCenterFloat
  , resource  =? "xm-keys"   --> doCenterFloat   -- help window (Alt+/)
  , resource  =? "xm-netwatch" --> doCenterFloat -- net panel (Alt+Ctrl+/)
  , resource  =? "xm-nightlight-panel" --> doCenterFloat -- night light (Alt+Ctrl+Z)
  , resource  =? "xm-theme-panel" --> doCenterFloat -- theme (Alt+Ctrl+T)
  , resource  =? "xm-overview" --> doCenterFloat -- all workspaces (Super)
  , className =? "Nsxiv"     --> doCenterFloat
  , className =? "flameshot" --> doFullFloat
  , className =? "copyq"     --> doCenterFloat
    -- asked for fullscreen before it opened (games, players started
    -- fullscreen): ewmhFullscreen only sees requests made after mapping, so
    -- it was tiled with the flag set, and its own fullscreen key did nothing
  , isFullscreen             --> fullscreenHook
  ] <> namedScratchpadManageHook scratchpads

-- Apps that ask for fullscreen on their own when they open (Terminator's
-- config, Claude remembering it from GNOME) tile instead. Others (video,
-- browsers) still go fullscreen when you ask them to.
fullscreenHook :: ManageHook
fullscreenHook = do
  cls <- className
  if cls `elem` tileInsteadOfFullscreen then idHook else doFullFloat
  where
    tileInsteadOfFullscreen = ["Terminator", "com.anthropic.Claude"]

------------------------------------------------------------------------
-- Fullscreen video hides the bar and tray; they come back when it leaves
-- fullscreen, closes, or you switch workspace. Runs after every change but
-- only calls xm-bar when the answer changes.

-- Nothing = not known yet (after login or restart): the first check always acts.
newtype BarHidden = BarHidden (Maybe Bool)
instance ExtensionClass BarHidden where
  initialValue = BarHidden Nothing

fullscreenBar :: X ()
fullscreenBar = do
  ws <- gets windowset
  let full = any (fillsScreen ws) (W.index ws)   -- windows on this workspace
  BarHidden hidden <- XS.get
  when (hidden /= Just full) $ do
    XS.put (BarHidden (Just full))
    -- Written here, in order; then xm-bar applies it. Its runs may start out
    -- of order: "fullscreen" then "windowed" as two commands once left the
    -- bar hidden, when a later-started hide finished last.
    dir <- io $ fromMaybe "/tmp" <$> lookupEnv "XDG_RUNTIME_DIR"
    let file = dir ++ "/xm-bar.state"
    io $ writeFile (file ++ ".new") (if full then "fullscreen\n" else "windowed\n")
    io $ renameFile (file ++ ".new") file
    spawn "xm-bar sync"

-- At login the bar and tray (xm-tray waits the same way) open once the
-- welcome screen is gone: under it, the bar's frost flashed as a white strip
-- before xm-splash was back on top. It holds this lock while it is up; no
-- welcome screen (Alt+Q), no wait. 20 s at most: it leaves after 15.
afterWelcome :: String
afterWelcome = "flock -s -w 20 \"${XDG_RUNTIME_DIR:-/tmp}/xm-splash.lock\" true; "

------------------------------------------------------------------------
-- Autostart. spawnOnce: not started again on xmonad restart.

myStartupHook :: X ()
myStartupHook = do
  spawnOnce "xrdb -merge ~/.Xresources; xsetroot -cursor_name left_ptr"
  spawnOnce "autorandr --change >/dev/null 2>&1; xm-wallpaper restore; xm-nightlight restore"
  -- in a virtual machine without OpenGL: with it the help window never showed
  -- there. No frost or blur then, all else the same
  spawnOnce "picom -b --config ~/.config/picom/picom.conf $(systemd-detect-virt -qv && echo --backend xrender)"
  spawnOnce "dunst"
  -- every start and restart (Alt+Q), so a listener that died comes back: the
  -- bar's volume, mic, bell and power icon follow changes made elsewhere
  -- through it; a second copy sees the first (its lock) and exits
  spawn "xm-events"
  spawnOnce "xm-kbd numlock"   -- Num Lock on at login; Alt+Q leaves it as you set it
  spawnOnce "xm-gestures"   -- three-finger swipe: previous / next workspace
  -- frosted new windows: on every start and restart (Alt+Q), not once, so a
  -- watcher that died comes back; a second copy sees the first and exits, or
  -- takes over from one that runs older code (after an install)
  spawn "xm-loading"
  spawn "xm-overview watch"   -- the pictures of hidden windows, for Super's overview; the same
  spawnOnce "rm -f \"${XDG_RUNTIME_DIR:-/tmp}/xm-awake\""   -- keep awake (Alt+Shift+A) ends with the session
  -- dim after 5 min idle, lock 60 s later; screen off after 10 min
  spawnOnce "xset s 300 60; xset dpms 600 600 600; xss-lock -n 'xm-dim idle' --transfer-sleep-lock -- xm-lock"
  -- every start and restart: Alt+Q brings the bar back (withSB), so the tray
  -- too, even after Alt+B took both away; xm-tray exits if one is running
  spawn "xm-tray"
  spawnOnce "xm-charge restore"      -- battery charge limit you last chose
  spawnOnce "xm-wifi-agent"          -- asks for Wi-Fi passwords (no icon)
  -- the power key opens the session menu instead of powering off right away
  spawnOnce "systemd-inhibit --what=handle-power-key --who=xmonad --why='Power key opens the session menu' --mode=block sleep infinity"
  spawn (afterWelcome ++ "sleep 2; xm-tray raise")   -- every start and restart: tray above the bar
  spawnOnce (afterWelcome ++ "sleep 2; copyq")   -- after the tray: its icon doesn't come to a later one
  -- USB drives: mount on plug-in with a pop-up; the bar's USB icon has the menu
  spawnOnce "udiskie --automount --notify --no-tray"

------------------------------------------------------------------------
-- xmobar: workspaces, layout and window title on the left

myPP :: PP
myPP = def
  { -- the spaces go into the name itself, so clickablePP makes the whole
    -- cell clickable, not just the digit
    ppRename          = \name _ -> pad name
  , ppCurrent         = xmobarColor cWhite cPurple
  , ppVisible         = xmobarColor cWhite cPurpleDark   -- shown on another monitor
  , ppHidden          = xmobarColor cWhite ""
  , ppHiddenNoWindows = xmobarColor cGrey ""
  , ppUrgent          = xmobarColor cWhite cRed
  , ppSep             = xmobarColor cPurpleDark "" "  |  "
  , ppWsSep           = ""
  , ppLayout          = xmobarColor cPurpleLight ""
  , ppOrder           = \parts -> case parts of
                          ws : layout : _title : extras -> ws : layout : extras
                          other                         -> other
  , ppExtras          = [programName]
  }

-- The focused window's program by its usual name, from its app class
-- instead of its title: "TelegramDesktop" -> "Telegram", our "xm-keys" ->
-- "Help". A class not in programNames is tidied: its last dotted part, a
-- "-desktop" / "-gtk" ending dropped, dashes as spaces, a capital first
-- ("org.gnome.Papers" -> "Papers", "gnome-tweaks" -> "Gnome tweaks").
programName :: X (Maybe String)
programName = withWindowSet $ \ws -> case W.peek ws of
  Nothing -> pure Nothing
  Just w  -> do
    cls <- runQuery className w
    res <- runQuery resource w
    let known k = M.lookup (map toLower k) programNames
        name    = fromMaybe (tidy cls) (maybe (known res) Just (known cls))
    winTitle <- runQuery title w
    -- 12 characters at most (was 30): the bar has room for that next to the
    -- right side's fixed-width fields, a longer name ran into them
    pure . Just . xmobarColor "#cccccc" "" . xmobarRaw . shorten 12 $
      if null name then winTitle else name
  where
    tidy = capitalise . map space . dropEnding . reverse . takeWhile (/= '.') . reverse
    dropEnding s = case find (`isSuffixOf` map toLower s) ["-desktop", "desktop", "-gtk"] of
      Just e | length s > length e -> take (length s - length e) s
      _                            -> s
    space c = if c `elem` "-_" then ' ' else c
    capitalise (c : cs) = toUpper c : cs
    capitalise []       = []

-- Programs whose app class isn't their name, keyed by class or instance in
-- lower case. 12 characters at most (the bar cuts the rest).
programNames :: M.Map String String
programNames = M.fromList
  [ ("telegramdesktop",      "Telegram"), ("telegram-desktop", "Telegram")
  , ("org.telegram.desktop", "Telegram")
  , ("signal",               "Signal"),   ("signal-desktop",   "Signal")
  , ("com.anthropic.claude", "Claude")
  , ("librewolf",            "LibreWolf")
  , ("org.gnome.nautilus",   "Files"),    ("nautilus",         "Files")
  , ("org.gnome.texteditor", "Text Editor")
  , ("org.gnome.loupe",      "Image Viewer")
  , ("org.gnome.settings",   "Settings"), ("gnome-control-center", "Settings")
  , ("org.gnome.diskutility", "Disks"),   ("gnome-disks",      "Disks")
  , ("org.gnome.fileroller", "Archives"), ("file-roller",      "Archives")
  , ("org.gnome.baobab",     "Disk Usage"), ("baobab",         "Disk Usage")
  , ("org.gnome.snapshot",   "Camera")
  , ("org.gnome.rhythmbox3", "Rhythmbox")
  , ("nm-connection-editor", "Network")
  , ("nvidia-settings",      "NVIDIA")
  , ("copyq",                "CopyQ")
  , ("nsxiv",                "nsxiv")
  , ("xm-keys",              "Help")        -- Alt+/
  , ("xm-netwatch",          "Net panel")   -- Alt+Ctrl+/
  , ("xm-nightlight-panel",  "Night light") -- Alt+Ctrl+Z
  , ("xm-theme-panel",       "Theme")       -- Alt+Ctrl+T
  , ("xm-overview",          "Workspaces")  -- Super
  ]

-- the scratchpad's hidden workspace stays out of the bar
-- xmonad knows the bar it is to stop by this very command: after an update that
-- changed it, Alt+Q left the old bar running under the new one. Hence the pkill
mySB = statusBarProp (afterWelcome ++ "pkill -x xmobar; rc=$(xm-bar config); exec xmobar \"${rc:-$HOME/.config/xmobar/xmobarrc}\"")   -- a shorter one on a small screen
         (clickablePP (filterOutWsPP [scratchpadWorkspaceTag] myPP))

------------------------------------------------------------------------

main :: IO ()
main = xmonad myConfig

-- Programs don't choose a workspace: a window opens where you are. Firefox's
-- session restore asked to go back to the workspace it was on (the 9th),
-- and ewmh obeys such requests (_NET_WM_DESKTOP). They are dropped before
-- ewmh sees them; the rest of ewmh (bar clicks, activation, fullscreen)
-- is untouched. Wraps the finished config, so it runs first.
noDesktopRequests :: XConfig l -> XConfig l
noDesktopRequests c = c { handleEventHook = \e -> do
    request <- getAtom "_NET_WM_DESKTOP"
    case e of
      ClientMessageEvent { ev_message_type = t } | t == request -> return (All True)
      _ -> handleEventHook c e }

-- The goodbye screen asks for the end of the session (xm-splash, once the
-- programs are closed): GDM takes over as xmonad exits. (loginctl
-- terminate-session stopped GDM's own session process too, which hung: 90 s
-- of black console before the login screen.)
logout :: Event -> X All
logout ClientMessageEvent { ev_message_type = t } = do
  request <- getAtom "_XM_LOGOUT"
  when (t == request) $ io exitSuccess
  pure (All True)
logout _ = pure (All True)

-- Before ewmh, which would move the focus at once.
zoomJumps :: XConfig l -> XConfig l
zoomJumps c = c { handleEventHook = \e -> do
    All goOn <- jumpZoom e
    if goOn then handleEventHook c e else pure (All False) }

-- xm-loading runs: it owns _XM_LOADING_WATCHER (X frees it if it dies).
watcherRuns :: X Bool
watcherRuns = withDisplay $ \d -> do
  watcher <- getAtom "_XM_LOADING_WATCHER"
  (/= none) <$> io (xGetSelectionOwner d watcher)

-- A program closing a tiled window: its place stays empty while the frost
-- puff fades there (xm-loading, PUFF seconds), then the neighbours move in.
-- Moved in at once, they lay under the fading puff. An invisible stand-in
-- (InputOnly: picom draws nothing, clicks go through) takes the window's
-- place in the layout; xprop marks it _XM_FREE when the puff is gone and
-- it leaves. Focus moves on at once, where it would have gone anyway. Only
-- with puffs (xm-loading runs), and only if another tiled window would move:
-- not for floating windows, nor a workspace's last window, nor a window
-- xmonad hid itself (workspace switch, fullscreen: it expects that unmap).
-- Whether a window closed or xmonad hid it, xm-loading learns from here:
-- every window a program unmaps is marked _XM_CLOSING (puff), every one
-- xmonad hides is marked iconic (none). xmonad unmaps before it marks a
-- window iconic, so xm-loading reading WM_STATE as the unmap came saw a
-- fullscreen LibreWolf "closing" on every workspace switch (10 ms late).
puffSeconds :: String
puffSeconds = "0.25"   -- xm-loading's PUFF

closingSlot :: Event -> X All
closingSlot UnmapEvent { ev_window = w, ev_send_event = synthetic } = do
  ws <- gets windowset
  expected <- gets (fromMaybe 0 . M.lookup w . waitingUnmap)
  puffs <- watcherRuns
  let tiled wk = filter (`M.notMember` W.floating ws) (W.integrate' (W.stack wk))
      moves wk = w `elem` tiled wk && length (tiled wk) > 1
      shown = map W.workspace (W.current ws : W.visible ws)
      closing = (synthetic || expected == 0) && puffs && W.member w ws
  -- before hide marks it iconic (windows, below or in xmonad's own unmanage)
  when closing $ withDisplay $ \d -> do
    mark <- getAtom "_XM_CLOSING"
    io $ changeProperty32 d w mark cARDINAL propModeReplace [1]
  if not (closing && any moves shown)
    then pure (All True)   -- xmonad's own handling
    else do
      p <- standIn
      windows (W.mapWorkspace (\wk -> wk { W.stack = holdPlace w p <$> W.stack wk }))
      -- windows gave it a client's event mask; with EnterWindow in it, the
      -- pointer resting in the slot as the puff went gave it the focus
      withDisplay $ \d -> io (selectInput d p propertyChangeMask)
      spawn ("sleep " ++ puffSeconds ++ "; xprop -id " ++ show p ++ " -f _XM_FREE 32c -set _XM_FREE 1")
      pure (All False)
closingSlot PropertyEvent { ev_window = p, ev_atom = a } = do
  free <- getAtom "_XM_FREE"
  if a /= free
    then pure (All True)
    else do
      windows (W.delete p)
      withDisplay $ \d -> io (destroyWindow d p)
      modify (\s -> s { mapped = S.delete p (mapped s), waitingUnmap = M.delete p (waitingUnmap s) })
      pure (All False)
closingSlot _ = pure (All True)

-- The stand-in: an InputOnly window that tells xmonad when it is marked.
standIn :: X Window
standIn = withDisplay $ \d -> io $ allocaSetWindowAttributes $ \a -> do
  set_override_redirect a True   -- xm-loading and picom leave it alone
  p <- createWindow d (defaultRootWindow d) 0 0 1 1 0 0 inputOnly
         (defaultVisual d (defaultScreen d)) cWOverrideRedirect a
  selectInput d p propertyChangeMask
  pure p

-- p takes w's place; if w had the focus, it goes where W.delete puts it
-- (the window below, else the one above), not to the stand-in.
holdPlace :: Window -> Window -> W.Stack Window -> W.Stack Window
holdPlace w p (W.Stack t ls rs)
  | t == w = case (rs, ls) of
      (r : rs', _)  -> W.Stack r (p : ls) rs'
      ([], l : ls') -> W.Stack l ls' [p]
      ([], [])      -> W.Stack p [] []
  | otherwise = W.Stack t (map swap ls) (map swap rs)
  where
    swap x = if x == w then p else x

-- The frost mark goes on before any other part of the manage hook runs:
-- docks' part shows the bar and tray at once (they aren't managed), and a
-- mark that came after was missed by xm-loading, frosted for good.
markFirst :: XConfig l -> XConfig l
markFirst c = c { manageHook = markLoading <> manageHook c <> underPopUps }

-- The whole config; also loaded by tests/haskell/KeyDump.hs.
myConfig = markFirst . zoomJumps . noDesktopRequests . ewmhFullscreen . setEwmhFullscreenHooks fullscreenHook doSink
     . addEwmhWorkspaceSort (pure (filterOutWs [scratchpadWorkspaceTag])) . ewmh
     . docks          -- keeps windows off the bar and tray
     . withSB mySB
       -- addDescrKeys' is the one way to turn myKeys into key bindings; the
       -- extra key it wants is Alt+/, already in myKeys and doing the
       -- same, and "drop 1" keeps that extra copy out of the help window
     . addDescrKeys' ((mod1Mask, xK_slash), cheatSheet . drop 1) myKeys
     $ def
         { modMask            = mod1Mask   -- Alt; programs use Super (mod4)
           -- only myKeys: addDescrKeys' adds them on top of these, and xmonad's
           -- built-in keys kept Alt+H (shrink) and Alt+? (help) alive
         , keys               = const M.empty
         , terminal           = myTerminal
         , workspaces         = myWorkspaces
         , borderWidth        = 3
         , normalBorderColor  = cBorder
         , focusedBorderColor = cFocus
         , layoutHook         = myLayout
         , manageHook         = myManageHook <> manageHook def
         , handleEventHook    = closingSlot <> superTap <> keepOverFullscreen <> keepOverview <> focusBack <> logout <> trayerAboveXmobarEventHook <> trayerPaddingXmobarEventHook <> handleEventHook def
         , startupHook        = myStartupHook >> firstLogin
         , logHook            = overFullscreen <> fullscreenBar
         }
