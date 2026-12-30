//go:build windows

// The client has downloaded, verified and unpacked the release. Swap application
// files on the same volume, smoke-test the result and roll back on failure.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

func version(dir string) string {
	b, err := os.ReadFile(filepath.Join(dir, "_internal", "docs", "feed.json"))
	if err != nil || len(b) > 131072 {
		return ""
	}
	var f struct {
		Version string `json:"version"`
	}
	if json.Unmarshal(b, &f) != nil {
		return ""
	}
	return f.Version
}

func validDir(path string) bool {
	st, err := os.Lstat(path)
	return err == nil && st.IsDir() && st.Mode()&os.ModeSymlink == 0
}

func present(path string) bool {
	st, err := os.Lstat(path)
	return err == nil && st.Mode().IsRegular()
}

func message(s string) {
	body, _ := syscall.UTF16PtrFromString(s)
	title, _ := syscall.UTF16PtrFromString("SparkMate · 版本更新")
	syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x30)
}

func launch(dir string, args ...string) error {
	cmd := exec.Command(filepath.Join(dir, "SparkMate.exe"), args...)
	cmd.Dir = dir
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}

func smoke(root string) bool {
	ctx, cancel := context.WithTimeout(context.Background(), 35*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, filepath.Join(root, "SparkMate.exe"), "--self-test")
	cmd.Dir = root
	return cmd.Run() == nil
}

func move(from, to string) error {
	for attempt := 0; attempt < 30; attempt++ {
		if err := os.Rename(from, to); err == nil {
			return nil
		}
		time.Sleep(100 * time.Millisecond)
	}
	return errors.New("文件被占用")
}

func run() error {
	if len(os.Args) != 4 {
		return errors.New("缺少更新参数")
	}
	me, err := os.Executable()
	if err != nil {
		return err
	}
	work := filepath.Dir(me)
	root := filepath.Dir(work)
	staged := filepath.Join(work, "new")
	backup := filepath.Join(work, "previous")
	before, after := os.Args[2], os.Args[3]
	if !strings.HasPrefix(filepath.Base(work), ".sparkmate-update-") ||
		!validDir(work) || !validDir(root) || !validDir(staged) ||
		before == "" || after == "" || before == after ||
		version(root) != before || version(staged) != after ||
		!present(filepath.Join(root, "Uninstall.exe")) ||
		!present(filepath.Join(root, "SparkMate.exe")) ||
		!present(filepath.Join(staged, "SparkMate.exe")) ||
		!validDir(filepath.Join(root, "_internal")) || !validDir(filepath.Join(staged, "_internal")) {
		return errors.New("更新目录或版本不匹配")
	}
	n, err := strconv.ParseUint(os.Args[1], 10, 32)
	if err != nil || n == 0 {
		return errors.New("进程参数无效")
	}
	parent, err := syscall.OpenProcess(syscall.SYNCHRONIZE, false, uint32(n))
	if err != nil {
		return err
	}
	defer syscall.CloseHandle(parent)
	if err = os.Mkdir(backup, 0700); err != nil {
		return err
	}
	if err = os.WriteFile(filepath.Join(work, "ready"), []byte("ok"), 0600); err != nil {
		return err
	}
	result, err := syscall.WaitForSingleObject(parent, 45000)
	if err != nil || result != syscall.WAIT_OBJECT_0 || !present(filepath.Join(work, "commit")) {
		return errors.New("原程序未正常结束，已停止更新")
	}
	if version(root) != before {
		return errors.New("版本已经变化，已停止更新")
	}
	type change struct{ src, dst string }
	var completed []change
	restore := func() error {
		for i := len(completed) - 1; i >= 0; i-- {
			p := completed[i]
			if move(p.dst, p.src) != nil {
				return errors.New("回退未完成，原程序文件保留在 " + backup)
			}
		}
		if launch(root, "--update-failed", filepath.Base(work)) != nil {
			return errors.New("已恢复原版本，请重新打开火花助手")
		}
		return nil
	}
	// Never replace the installation root or move user-selected data folders.
	entries := []string{"SparkMate.exe", "_internal"}
	if present(filepath.Join(staged, "Uninstall.exe")) {
		entries = append(entries, "Uninstall.exe")
	}
	for _, pair := range [][2]string{{root, backup}, {staged, root}} {
		for _, name := range entries {
			p := change{filepath.Join(pair[0], name), filepath.Join(pair[1], name)}
			if move(p.src, p.dst) != nil {
				return restore()
			}
			completed = append(completed, p)
		}
	}
	if version(root) != after || !smoke(root) {
		return restore()
	}
	if launch(root, "--updated", filepath.Base(work)) != nil {
		return restore()
	}
	return nil
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		if len(os.Args) == 4 {
			message("未能完成更新。\n" + err.Error())
		}
		os.Exit(1)
	}
}
