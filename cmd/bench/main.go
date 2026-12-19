// Command bench is both the standalone CLI and the local FastAPI worker.
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"

	"github.com/abtimist/integration-bench/internal/engine"
)

const (
	maxInput  = 32 << 10
	maxOutput = 128 << 10
	usage     = "usage: bench run <scenario-id> | check | catalog | replay < snapshot-or-evidence.json | verify < evidence.json"
)

func main() {
	code, err := run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr)
	if err != nil {
		fmt.Fprintln(os.Stderr, "bench:", err)
		os.Exit(2)
	}
	os.Exit(code)
}

func run(args []string, in io.Reader, out, stderr io.Writer) (int, error) {
	if len(args) == 1 && (args[0] == "replay" || args[0] == "verify") {
		spec, saved, err := readReplay(in)
		if err != nil {
			return 2, err
		}
		if args[0] == "verify" {
			return verifyEvidence(spec, saved, out, stderr)
		}
		return report(spec, out)
	}
	specs, err := engine.Catalog()
	if err != nil {
		return 2, err
	}
	switch {
	case len(args) == 1 && args[0] == "catalog":
		return 0, emit(out, specs)
	case len(args) == 1 && args[0] == "check":
		return verify(specs, out)
	case len(args) == 2 && args[0] == "run":
		for _, s := range specs {
			if s.Scenario.ID == args[1] {
				return report(s, out)
			}
		}
		return 2, errors.New("unknown scenario, use bench catalog to list IDs")
	default:
		return 2, errors.New(usage)
	}
}

// Both commands execute the original input. Only verify compares the saved report.
func readReplay(in io.Reader) (engine.Snapshot, map[string]any, error) {
	var spec engine.Snapshot
	var saved map[string]any
	data, err := io.ReadAll(io.LimitReader(in, maxInput+1))
	if err != nil || len(data) > maxInput {
		return spec, nil, errors.New("cannot read input or file exceeds 32 KiB")
	}
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(data, &fields); err != nil {
		return spec, nil, errors.New("expected one JSON snapshot or exported run")
	}
	if version, ok := fields["evidence_version"]; ok {
		var v int
		if err := json.Unmarshal(version, &v); err != nil {
			return spec, nil, errors.New("expected integer evidence_version 1")
		}
		if v != 1 {
			return spec, nil, fmt.Errorf("unsupported evidence_version %d (expected 1)", v)
		}
		if len(fields) != 3 || fields["snapshot"] == nil ||
			json.Unmarshal(fields["report"], &saved) != nil || len(saved) == 0 {
			return spec, nil, errors.New("expected an exported run with report and snapshot")
		}
		data = fields["snapshot"]
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&spec); err != nil {
		return spec, nil, errors.New("expected one v1 snapshot")
	}
	return spec, saved, nil
}

func report(s engine.Snapshot, out io.Writer) (int, error) {
	result, err := engine.Execute(s)
	if err != nil {
		return 2, err
	}
	return 0, emit(out, result)
}

func emit(out io.Writer, v any) error {
	data, err := json.Marshal(v)
	if err != nil {
		return err
	}
	if len(data)+1 > maxOutput {
		return errors.New("report too large")
	}
	_, err = out.Write(append(data, '\n'))
	return err
}
