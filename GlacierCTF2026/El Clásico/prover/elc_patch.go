package sw_emulated

import "os"

// elcEnv returns an environment variable (challenge helper).
func elcEnv(k string) string { return os.Getenv(k) }

// elcBool returns 1 when the env var is "1"/"true".
func elcBool(k string) uint64 {
	v := os.Getenv(k)
	if v == "1" || v == "true" {
		return 1
	}
	return 0
}