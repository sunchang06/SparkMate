package main

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"image"
	"image/color"
	"image/png"
	"io"
	"reflect"
	"strings"
	"testing"
	"time"
)

func local(day, hour, minute int) time.Time {
	return time.Date(2026, 12, day, hour, minute, 43, 0, time.FixedZone("test", 8*3600))
}

func TestCurrentMinuteAndReplacement(t *testing.T) {
	s := newSchedule(1, []job{
		{"x", "08:00"}, {"z", "18:00"}, {"y", "08:00"}, {"x", "08:00"},
		{"", "08:00"}, {"bad", "8:00"}, {"bad2", "24:01"}, {"bad3", "08:60"},
	})
	if len(s.buckets) != 2 {
		t.Fatal("invalid jobs included")
	}
	now := local(8, 8, 0)
	got, ok := s.check(now)
	want := dueEvent{"due", 1, "2026-12-08 08:00", []string{"x", "y"}}
	if !ok || !reflect.DeepEqual(got, want) {
		t.Fatalf("bad first check %#v", got)
	}
	if _, ok := s.check(now.Add(time.Second)); ok {
		t.Fatal("repeated minute")
	}
	s = newSchedule(2, []job{{"fresh", "08:00"}})
	if g, ok := s.check(now); !ok || g.Generation != 2 || !reflect.DeepEqual(g.IDs, []string{"fresh"}) {
		t.Fatalf("new plan did not run immediately %#v", g)
	}
	s = newSchedule(3, nil)
	if _, ok := s.check(now); ok {
		t.Fatal("empty replacement retained tasks")
	}
}

func TestDayBoundaryAndWake(t *testing.T) {
	s := newSchedule(9, []job{{"a", "23:59"}, {"b", "00:00"}, {"c", "00:01"}})
	for _, test := range []struct {
		at time.Time
		id string
	}{
		{local(21, 23, 59), "a"}, {local(22, 0, 0), "b"},
		{local(22, 8, 30), ""}, // the machine slept through 00:01
		{local(22, 23, 59), "a"}, {local(23, 23, 59), "a"},
	} {
		g, ok := s.check(test.at)
		if ok != (test.id != "") || (ok && (len(g.IDs) != 1 || g.IDs[0] != test.id)) {
			t.Fatalf("unexpected wake result %#v", g)
		}
	}
}

func avatar(t *testing.T, width int, value uint8) string {
	t.Helper()
	p := image.NewNRGBA(image.Rect(0, 0, width, side))
	p.SetNRGBA(0, 0, color.NRGBA{R: value, G: 65, B: 241, A: 120})
	p.SetNRGBA(0, 1, color.NRGBA{R: 21, G: 115, B: 43, A: 255})
	var buf bytes.Buffer
	if err := png.Encode(&buf, p); err != nil {
		t.Fatal(err)
	}
	return base64.StdEncoding.EncodeToString(buf.Bytes())
}

func TestDecodeBoundaries(t *testing.T) {
	png64 := avatar(t, side, 190)
	out, err := base64.StdEncoding.DecodeString(decodePhoto(png64))
	if err != nil || len(out) != side*side*4 {
		t.Fatal("bad decoded size")
	}
	if !bytes.Equal(out[:4], []byte{190, 65, 241, 120}) ||
		!bytes.Equal(out[4*side:4*side+4], []byte{21, 115, 43, 255}) {
		t.Fatal("expected straight RGBA in row-major order")
	}
	for _, s := range []string{"", "bad data", png64[:60], png64 + "\r\n",
		avatar(t, 37, 120), avatar(t, 35, 120), strings.Repeat("0", maxEncoded+1)} {
		if decodePhoto(s) != "" {
			t.Fatal("accepted invalid photo")
		}
	}
}

func TestConcurrentProtocolAndEOF(t *testing.T) {
	var input, output bytes.Buffer
	enc := json.NewEncoder(&input)
	input.WriteString("bad input\n{\"op\":\"unknown\"}\n")
	items := make([]string, maxBatch)
	for i := range items {
		if i%5 != 0 {
			items[i] = avatar(t, side, byte(i))
		}
	}
	for i := 1; i <= 6; i++ {
		if err := enc.Encode(request{Op: "photos", ID: int64(i), Items: items}); err != nil {
			t.Fatal(err)
		}
	}
	for _, n := range []int{0, 65} {
		if err := enc.Encode(request{Op: "photos", ID: int64(n), Items: make([]string, n)}); err != nil {
			t.Fatal(err)
		}
	}
	input.WriteString("{\"op\":\"schedule\",\"generation\":14,\"jobs\":[{\"id\":\"x\",\"hm\":\"08:17\"}]}\n")
	if err := run(&input, &output, func() time.Time { return local(21, 8, 17) }); err != nil {
		t.Fatal(err)
	}
	dec := json.NewDecoder(&output)
	var ready map[string]string
	if err := dec.Decode(&ready); err != nil || ready["event"] != "ready" {
		t.Fatal("ready must be first")
	}
	seen := map[int64]bool{}
	due := 0
	for {
		var raw json.RawMessage
		if err := dec.Decode(&raw); err == io.EOF {
			break
		} else if err != nil {
			t.Fatal(err)
		}
		var p photoEvent
		if err := json.Unmarshal(raw, &p); err != nil {
			t.Fatal(err)
		}
		if p.Event == "due" {
			var got dueEvent
			if json.Unmarshal(raw, &got) != nil || got.Generation != 14 || got.At != "2026-12-21 08:17" ||
				!reflect.DeepEqual(got.IDs, []string{"x"}) {
				t.Fatal("bad schedule response")
			}
			due++
			continue
		}
		if p.Event != "photos" || seen[p.ID] {
			t.Fatal("missing, invalid or duplicate event")
		}
		seen[p.ID] = true
		if p.ID == 0 || p.ID == 65 {
			if p.Items == nil || len(p.Items) != 0 {
				t.Fatal("expected empty array")
			}
			continue
		}
		if len(p.Items) != maxBatch {
			t.Fatal("wrong batch size")
		}
		for k, v := range p.Items {
			if k%5 == 0 {
				if v != "" {
					t.Fatal("invalid input did not retain empty slot")
				}
				continue
			}
			buf, err := base64.StdEncoding.DecodeString(v)
			if err != nil || len(buf) != side*side*4 || buf[0] != byte(k) {
				t.Fatal("image order changed")
			}
		}
	}
	if len(seen) != 8 || due != 1 {
		t.Fatalf("received %d batches and %d due notifications", len(seen), due)
	}
}

func TestTimerRechecksClockIndependentOfInput(t *testing.T) {
	plans := make(chan schedule)
	due := make(chan dueEvent)
	times := make(chan time.Time, 3)
	times <- local(11, 18, 8)
	times <- local(11, 18, 10)
	go runTimer(plans, due, func() time.Time {
		select {
		case now := <-times:
			return now
		default:
			return local(11, 18, 10)
		}
	})
	defer close(plans)
	plans <- newSchedule(2, []job{{"missed", "18:09"}, {"now", "18:10"}})
	select {
	case event := <-due:
		if !reflect.DeepEqual(event.IDs, []string{"now"}) {
			t.Fatal("replayed skipped minute")
		}
	case <-time.After(1500 * time.Millisecond):
		t.Fatal("timer stopped waiting for stdin")
	}
}
