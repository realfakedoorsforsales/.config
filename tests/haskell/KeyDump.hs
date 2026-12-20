-- Prints the key bindings xmonad really ends up with (myConfig, after every
-- config modifier, which may add keys of their own):
--   KEY <modifier mask> <keysym name>
-- and the ones xmonad.hs names itself (myKeys), as the cheat sheet shows them:
--   NAMED <modifier mask> <keysym name> <cheat-sheet line>
-- Built by tests/test_static.py from a copy of xmonad.hs made into module Config.
import qualified Data.Map as M
import Config (myConfig, myKeys)
import XMonad
import XMonad.Util.NamedActions (showKm)

main :: IO ()
main = do
  let conf = myConfig { layoutHook = Layout (layoutHook myConfig) }
      heading = (== (0, 0))   -- section titles in the cheat sheet
  mapM_ (\(m, s) -> putStrLn ("KEY " ++ show m ++ " " ++ keysymToString s))
        (filter (not . heading) (M.keys (keys conf conf)))
  mapM_ (\b@((m, s), _) -> putStrLn ("NAMED " ++ show m ++ " " ++ keysymToString s ++ " " ++ unwords (showKm [b])))
        (filter (not . heading . fst) (myKeys conf))
