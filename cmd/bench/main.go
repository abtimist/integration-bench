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
	usage     = "usage: bench run <scenario-id> | check | catalog | replay < snapshot-or-evidence.json"
)

func main() {
	code, err := run(os.Args[1:], os.Stdin, os.Stdout)
	if err != nil {
		fmt.Fprintln(os.Stderr, "bench:", err)
		os.Exit(2)
	}
	os.Exit(code)
}

func run(args []string, in io.Reader, out io.Writer) (int, error) {
	if len(args) == 1 && args[0] == "replay" {
		data, err := io.ReadAll(io.LimitReader(in, maxInput+1))
		if err != nil || len(data) > maxInput {
			return 2, errors.New("invalid snapshot size")
		}
		spec, err := replayInput(data)
		if err != nil {
			return 2, err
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

// Recompute from the original inputs only. The saved report is for inspection.
func replayInput(data []byte) (engine.Snapshot, error) {
	var spec engine.Snapshot
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(data, &fields); err != nil {
		return spec, errors.New("expected one snapshot or evidence file")
	}
	if _, ok := fields["evidence_version"]; ok {
		var evidence struct {
			Version  int                        `json:"evidence_version"`
			Snapshot json.RawMessage            `json:"snapshot"`
			Report   map[string]json.RawMessage `json:"report"`
		}
		if err := json.Unmarshal(data, &evidence); err != nil || len(fields) != 3 || evidence.Version != 1 || len(evidence.Report) == 0 {
			return spec, errors.New("invalid or unsupported evidence file")
		}
		data = evidence.Snapshot
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&spec); err != nil {
		return spec, errors.New("expected one v1 snapshot")
	}
	return spec, nil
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
