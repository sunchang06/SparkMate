// SparkMate's local timer and PNG decoder. The parent owns all messaging,
// persistence, final schedule checks and deduplication.
package main

import (
	"bufio"
	"bytes"
	"encoding/base64"
	"encoding/json"
	"image"
	"image/draw"
	"image/png"
	"io"
	"os"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	maxBatch   = 64
	maxEncoded = 65536
	side       = 36
	maxLine    = 5 << 20 // enough for 64 full-size base64 inputs and JSON framing
)

type job struct {
	ID string `json:"id"`
	HM string `json:"hm"`
}

type request struct {
	Op         string   `json:"op"`
	Generation int64    `json:"generation"`
	Jobs       []job    `json:"jobs"`
	ID         int64    `json:"id"`
	Items      []string `json:"items"`
}

type dueEvent struct {
	Event      string   `json:"event"`
	Generation int64    `json:"generation"`
	At         string   `json:"at"`
	IDs        []string `json:"ids"`
}

type photoEvent struct {
	Event string   `json:"event"`
	ID    int64    `json:"id"`
	Items []string `json:"items"`
}

type schedule struct {
	generation int64
	buckets    map[string][]string
	last       string
}

func newSchedule(generation int64, jobs []job) schedule {
	s := schedule{generation: generation, buckets: make(map[string][]string)}
	seen := make(map[string]bool, len(jobs))
	for _, j := range jobs {
		if j.ID == "" || seen[j.ID] || len(j.HM) != 5 {
			continue
		}
		if _, err := time.Parse("15:04", j.HM); err != nil {
			continue
		}
		s.buckets[j.HM] = append(s.buckets[j.HM], j.ID)
		seen[j.ID] = true
	}
	return s
}

func (s *schedule) check(now time.Time) (dueEvent, bool) {
	at := now.Format("2006-01-02 15:04")
	if s.last == at {
		return dueEvent{}, false
	}
	s.last = at
	ids := s.buckets[now.Format("15:04")]
	if len(ids) == 0 {
		return dueEvent{}, false
	}
	return dueEvent{"due", s.generation, at, ids}, true
}

func runTimer(plans <-chan schedule, due chan<- dueEvent, now func() time.Time) {
	defer close(due)
	ticker := time.NewTicker(500 * time.Millisecond)
	defer ticker.Stop()
	var plan schedule
	for {
		select {
		case next, ok := <-plans:
			if !ok {
				return
			}
			plan = next
		case <-ticker.C:
		}
		// On resume the ticker itself may carry an old timestamp. Never
		// enumerate missed minutes or infer a time from elapsed ticks.
		if event, ready := plan.check(now()); ready {
			due <- event
		}
	}
}

func decodePhoto(encoded string) string {
	if len(encoded) == 0 || len(encoded) > maxEncoded || strings.ContainsAny(encoded, "\r\n") {
		return ""
	}
	data, err := base64.StdEncoding.Strict().DecodeString(encoded)
	if err != nil {
		return ""
	}
	config, err := png.DecodeConfig(bytes.NewReader(data))
	if err != nil || config.Width != side || config.Height != side {
		return ""
	}
	src, err := png.Decode(bytes.NewReader(data))
	if err != nil {
		return ""
	}
	// Tk expects straight (not premultiplied) alpha at the edge of a circle.
	img := image.NewNRGBA(image.Rect(0, 0, side, side))
	draw.Draw(img, img.Bounds(), src, src.Bounds().Min, draw.Src)
	return base64.StdEncoding.EncodeToString(img.Pix)
}

type batch struct {
	result photoEvent
	left   atomic.Int32
}

type photoWork struct {
	batch *batch
	index int
	input string
}

func enqueue(req request, work chan<- photoWork, photos chan<- photoEvent) {
	count := len(req.Items)
	if count > maxBatch {
		count = 0
	}
	b := &batch{result: photoEvent{"photos", req.ID, make([]string, count)}}
	// Only the scanner enqueues. Do not wait behind unbounded image input:
	// the parent treats empty slots as unavailable thumbnails.
	if count == 0 || count > cap(work)-len(work) {
		photos <- b.result
		return
	}
	b.left.Store(int32(count))
	for index, data := range req.Items {
		work <- photoWork{b, index, data}
	}
}

func decodeWorker(work <-chan photoWork, photos chan<- photoEvent) {
	for task := range work {
		b := task.batch
		b.result.Items[task.index] = decodePhoto(task.input)
		if b.left.Add(-1) == 0 {
			photos <- b.result
		}
	}
}

// A single writer keeps each JSON line intact. Check the timer queue before
// each response so a burst of photo work can't starve a due notification.
func writeEvents(enc *json.Encoder, due <-chan dueEvent, photos <-chan photoEvent) error {
	var err error
	for due != nil || photos != nil {
		var event any
		select {
		case d, ok := <-due:
			if !ok {
				due = nil
				continue
			}
			event = d
		default:
			select {
			case d, ok := <-due:
				if !ok {
					due = nil
					continue
				}
				event = d
			case p, ok := <-photos:
				if !ok {
					photos = nil
					continue
				}
				event = p
			}
		}
		// Drain on a broken output pipe so producers can still exit at EOF.
		if err == nil {
			err = enc.Encode(event)
		}
	}
	return err
}

func run(input io.Reader, output io.Writer, now func() time.Time) error {
	enc := json.NewEncoder(output)
	if err := enc.Encode(map[string]string{"event": "ready"}); err != nil {
		return err
	}
	plans := make(chan schedule)
	due := make(chan dueEvent, 16)
	photos := make(chan photoEvent, 16)
	work := make(chan photoWork, 32*maxBatch)
	done := make(chan error, 1)
	go func() { done <- writeEvents(enc, due, photos) }()
	go runTimer(plans, due, now)
	var workers sync.WaitGroup
	for range min(8, max(2, runtime.GOMAXPROCS(0))) {
		workers.Add(1)
		go func() { defer workers.Done(); decodeWorker(work, photos) }()
	}
	scanner := bufio.NewScanner(input)
	scanner.Buffer(make([]byte, 65536), maxLine)
	for scanner.Scan() {
		var req request
		if json.Unmarshal(scanner.Bytes(), &req) != nil {
			continue
		}
		switch req.Op {
		case "schedule":
			plans <- newSchedule(req.Generation, req.Jobs)
		case "photos":
			enqueue(req, work, photos)
		}
	}
	close(plans)
	close(work)
	workers.Wait()
	close(photos)
	if err := <-done; err != nil {
		return err
	}
	return scanner.Err()
}

func main() {
	if run(os.Stdin, os.Stdout, time.Now) != nil {
		os.Exit(1)
	}
}
