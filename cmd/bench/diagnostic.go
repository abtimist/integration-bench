package main

import (
	"fmt"
	"maps"
	"reflect"
	"slices"
	"strconv"
)

// Keep the complete grouped differences on stdout. Pick a single concrete
// change for the terminal, preferring checks over their derived descriptions.
func (v verification) mismatch() string {
	key := slices.Sorted(maps.Keys(v.Differences))[0]
	for _, k := range []string{
		"scenario", "result.checks", "result.duration", "result.steps", "result.passed",
		"baseline.checks", "baseline.duration", "baseline.steps",
	} {
		if _, ok := v.Differences[k]; ok {
			key = k
			break
		}
	}
	path, d := v.Differences[key].firstField(key)
	return fmt.Sprintf("bench: replay mismatch for %s\n  %s\n  recorded %s, replayed %s",
		v.Scenario, brief(path), display(d.Recorded), display(d.Replayed))
}

type missing struct{}

// Both sides have already been normalized to JSON maps, slices and scalars.
func (d difference) firstField(path string) (string, difference) {
	a, aList := d.Recorded.([]any)
	b, bList := d.Replayed.([]any)
	if aList && bList {
		first := -1
		checks := path == "result.checks" || path == "baseline.checks"
		for i := range min(len(a), len(b)) {
			if reflect.DeepEqual(a[i], b[i]) {
				continue
			}
			if first == -1 {
				first = i
			}
			// A changed failure is more useful than incidental timing drift.
			if checks && (a[i].(map[string]any)["passed"] == false || b[i].(map[string]any)["passed"] == false) {
				first = i
				break
			}
		}
		if first == -1 {
			return path + ".length", difference{len(a), len(b)}
		}
		p, change := (difference{a[first], b[first]}).firstField(fmt.Sprintf("%s[%d]", path, first))
		if checks {
			p += fmt.Sprintf(" (%s)", b[first].(map[string]any)["name"])
		}
		return p, change
	}
	left, lmap := d.Recorded.(map[string]any)
	right, rmap := d.Replayed.(map[string]any)
	if lmap && rmap {
		keys := maps.Clone(left)
		maps.Copy(keys, right)
		for _, k := range slices.Sorted(maps.Keys(keys)) {
			before, exists := left[k]
			if !exists {
				before = missing{}
			}
			after, exists := right[k]
			if !exists {
				after = missing{}
			}
			if !reflect.DeepEqual(before, after) {
				return (difference{before, after}).firstField(path + "." + k)
			}
		}
	}
	return path, d
}

func display(value any) string {
	switch v := value.(type) {
	case missing:
		return "<missing>"
	case nil:
		return "null"
	case map[string]any:
		return "<object>"
	case []any:
		return "<array>"
	case string:
		return `"` + brief(v) + `"`
	default:
		return fmt.Sprint(v)
	}
}

// Keep user-visible values on one line. Full strings stay in the JSON.
func brief(text string) string {
	quoted := strconv.Quote(text)
	runes := []rune(quoted[1 : len(quoted)-1])
	if len(runes) > 96 {
		return string(runes[:56]) + "..." + string(runes[len(runes)-32:])
	}
	return string(runes)
}
