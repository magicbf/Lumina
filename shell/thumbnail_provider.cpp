#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <objidl.h>
#include <thumbcache.h>

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <new>
#include <string>

namespace {
constexpr GUID provider_id = {
    0x10faa219, 0x1089, 0x40f9, {0xa8, 0x91, 0x2d, 0x06, 0x4a, 0xea, 0x74, 0x2c}
};
constexpr GUID wic_provider_id = {
    0xc7657c4a, 0x9f68, 0x40fa, {0xa4, 0xdf, 0x96, 0xbc, 0x08, 0xeb, 0x35, 0x51}
};
constexpr UINT max_edge = 1024;
constexpr DWORD max_image_bytes = 128 * 1024 * 1024;
HMODULE module = nullptr;
std::atomic<long> objects{0};

struct Handle {
    HANDLE value;
    ~Handle() { if (value) CloseHandle(value); }
};

struct View {
    BYTE* data;
    ~View() { if (data) UnmapViewOfFile(data); }
};

struct ImageHeader {
    std::uint32_t width;
    std::uint32_t height;
};

HRESULT try_wic(IStream* stream, UINT edge, HBITMAP* bitmap, WTS_ALPHATYPE* alpha) {
    IInitializeWithStream* initialize = nullptr;
    HRESULT result = CoCreateInstance(wic_provider_id, nullptr, CLSCTX_INPROC_SERVER,
                                      IID_PPV_ARGS(&initialize));
    if (FAILED(result)) return result;

    result = initialize->Initialize(stream, STGM_READ);
    IThumbnailProvider* provider = nullptr;
    if (SUCCEEDED(result)) result = initialize->QueryInterface(IID_PPV_ARGS(&provider));
    if (SUCCEEDED(result)) {
        result = provider->GetThumbnail(edge, bitmap, alpha);
        provider->Release();
    }
    initialize->Release();
    return result;
}

HRESULT read_stream(IStream* stream, BYTE* target, DWORD size) {
    LARGE_INTEGER start{};
    HRESULT result = stream->Seek(start, STREAM_SEEK_SET, nullptr);
    if (FAILED(result)) return result;
    for (DWORD offset = 0; offset < size;) {
        const DWORD count = (std::min)(size - offset, DWORD(1024 * 1024));
        ULONG copied = 0;
        result = stream->Read(target + offset, count, &copied);
        if (FAILED(result)) return result;
        if (!copied) return STG_E_READFAULT;
        offset += copied;
    }
    return S_OK;
}

bool render_in_worker(HANDLE mapping, DWORD size, UINT edge) {
    wchar_t dll_path[32768];
    const DWORD length = GetModuleFileNameW(module, dll_path, ARRAYSIZE(dll_path));
    if (length == 0 || length == ARRAYSIZE(dll_path)) return false;
    std::wstring path(dll_path, length);
    path.resize(path.find_last_of(L'\\') + 1);
    path += L"Lumina.exe";
    std::wstring command = L"\"" + path + L"\" --thumbnail "
        + std::to_wstring(reinterpret_cast<std::uintptr_t>(mapping)) + L" "
        + std::to_wstring(size) + L" " + std::to_wstring(edge);

    // Inherit exactly the shared buffer and decode outside the Shell process.
    SIZE_T bytes = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &bytes);
    if (!bytes) return false;
    void* memory = HeapAlloc(GetProcessHeap(), 0, bytes);
    if (!memory) return false;
    auto attributes = static_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(memory);
    bool launched = false;
    PROCESS_INFORMATION process{};
    if (InitializeProcThreadAttributeList(attributes, 1, 0, &bytes)) {
        STARTUPINFOEXW startup{};
        startup.StartupInfo.cb = sizeof(startup);
        startup.lpAttributeList = attributes;
        if (UpdateProcThreadAttribute(attributes, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                      &mapping, sizeof(mapping), nullptr, nullptr)) {
            launched = CreateProcessW(path.c_str(), command.data(), nullptr, nullptr, TRUE,
                                      EXTENDED_STARTUPINFO_PRESENT | CREATE_NO_WINDOW,
                                      nullptr, nullptr, &startup.StartupInfo, &process);
        }
        DeleteProcThreadAttributeList(attributes);
    }
    HeapFree(GetProcessHeap(), 0, memory);
    if (!launched) return false;

    Handle worker{process.hProcess};
    Handle thread{process.hThread};
    if (WaitForSingleObject(worker.value, 12000) != WAIT_OBJECT_0) {
        TerminateProcess(worker.value, 1);
        return false;
    }
    DWORD exit_code = 1;
    return GetExitCodeProcess(worker.value, &exit_code) && exit_code == 0;
}

HRESULT try_lumina(IStream* stream, UINT edge, HBITMAP* bitmap, WTS_ALPHATYPE* alpha) {
    STATSTG stat{};
    const HRESULT status = stream->Stat(&stat, STATFLAG_NONAME);
    if (FAILED(status)) return status;
    if (stat.cbSize.QuadPart == 0 || stat.cbSize.QuadPart > max_image_bytes) return E_FAIL;

    const auto size = static_cast<DWORD>(stat.cbSize.QuadPart);
    const DWORD buffer_size = size + sizeof(ImageHeader) + edge * edge * 4;
    SECURITY_ATTRIBUTES security{sizeof(security), nullptr, TRUE};
    Handle mapping{CreateFileMappingW(INVALID_HANDLE_VALUE, &security, PAGE_READWRITE,
                                      0, buffer_size, nullptr)};
    if (!mapping.value) return HRESULT_FROM_WIN32(GetLastError());
    View view{static_cast<BYTE*>(MapViewOfFile(mapping.value, FILE_MAP_WRITE, 0, 0, buffer_size))};
    if (!view.data) return HRESULT_FROM_WIN32(GetLastError());
    const auto data = view.data;

    HRESULT result = read_stream(stream, data, size);
    if (SUCCEEDED(result)) {
        result = E_FAIL;
        if (render_in_worker(mapping.value, size, edge)) {
            ImageHeader header{};
            std::memcpy(&header, data + size, sizeof(header));
            if (header.width && header.width <= edge && header.height && header.height <= edge) {
                BITMAPINFO info{};
                info.bmiHeader.biSize = sizeof(info.bmiHeader);
                info.bmiHeader.biWidth = static_cast<LONG>(header.width);
                info.bmiHeader.biHeight = -static_cast<LONG>(header.height);
                info.bmiHeader.biPlanes = 1;
                info.bmiHeader.biBitCount = 32;
                info.bmiHeader.biCompression = BI_RGB;
                void* pixels = nullptr;
                *bitmap = CreateDIBSection(nullptr, &info, DIB_RGB_COLORS, &pixels, nullptr, 0);
                if (*bitmap) {
                    std::memcpy(pixels, data + size + sizeof(header), header.width * header.height * 4);
                    *alpha = WTSAT_ARGB;
                    result = S_OK;
                }
            }
        }
    }
    return result;
}

class Thumbnail final : public IThumbnailProvider, public IInitializeWithStream {
public:
    Thumbnail() { ++objects; }
    ~Thumbnail() { if (stream_) stream_->Release(); --objects; }

    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (id == IID_IUnknown || id == __uuidof(IThumbnailProvider))
            *out = static_cast<IThumbnailProvider*>(this);
        else if (id == __uuidof(IInitializeWithStream))
            *out = static_cast<IInitializeWithStream*>(this);
        else
            return E_NOINTERFACE;
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return ++refs_; }
    ULONG STDMETHODCALLTYPE Release() override {
        const ULONG left = --refs_;
        if (!left) delete this;
        return left;
    }
    HRESULT STDMETHODCALLTYPE Initialize(IStream* stream, DWORD) override {
        if (!stream) return E_POINTER;
        if (stream_) return HRESULT_FROM_WIN32(ERROR_ALREADY_INITIALIZED);
        stream->AddRef();
        stream_ = stream;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetThumbnail(UINT edge, HBITMAP* bitmap, WTS_ALPHATYPE* alpha) override {
        if (!bitmap || !alpha) return E_POINTER;
        *bitmap = nullptr;
        *alpha = WTSAT_UNKNOWN;
        if (!stream_ || !edge) return E_UNEXPECTED;
        edge = (std::min)(edge, max_edge);
        try {
            const HRESULT result = try_wic(stream_, edge, bitmap, alpha);
            if (SUCCEEDED(result) && *bitmap) return result;
            if (*bitmap) {
                DeleteObject(*bitmap);
                *bitmap = nullptr;
            }
            return try_lumina(stream_, edge, bitmap, alpha);
        } catch (const std::bad_alloc&) {
            return E_OUTOFMEMORY;
        } catch (...) {
            return E_FAIL;
        }
    }

private:
    std::atomic<ULONG> refs_{1};
    IStream* stream_ = nullptr;
};

class Factory final : public IClassFactory {
public:
    Factory() { ++objects; }
    ~Factory() { --objects; }

    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (id != IID_IUnknown && id != IID_IClassFactory) return E_NOINTERFACE;
        *out = static_cast<IClassFactory*>(this);
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return ++refs_; }
    ULONG STDMETHODCALLTYPE Release() override {
        const ULONG left = --refs_;
        if (!left) delete this;
        return left;
    }
    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* outer, REFIID id, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        auto thumbnail = new (std::nothrow) Thumbnail();
        if (!thumbnail) return E_OUTOFMEMORY;
        const HRESULT result = thumbnail->QueryInterface(id, out);
        thumbnail->Release();
        return result;
    }
    HRESULT STDMETHODCALLTYPE LockServer(BOOL lock) override {
        if (lock) ++objects; else --objects;
        return S_OK;
    }

private:
    std::atomic<ULONG> refs_{1};
};
}  // namespace

extern "C" BOOL WINAPI DllMain(HINSTANCE dll, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) module = dll;
    return TRUE;
}

extern "C" __declspec(dllexport) HRESULT WINAPI DllGetClassObject(REFCLSID id, REFIID iid, void** out) {
    if (!out) return E_POINTER;
    *out = nullptr;
    if (id != provider_id) return CLASS_E_CLASSNOTAVAILABLE;
    auto factory = new (std::nothrow) Factory();
    if (!factory) return E_OUTOFMEMORY;
    const HRESULT result = factory->QueryInterface(iid, out);
    factory->Release();
    return result;
}

extern "C" __declspec(dllexport) HRESULT WINAPI DllCanUnloadNow() {
    return objects == 0 ? S_OK : S_FALSE;
}
