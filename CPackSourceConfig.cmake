# =============================================================================
# CPackSourceConfig.cmake - Source Archive Configuration for jq Windows & DOS
# =============================================================================

set(CPACK_SOURCE_GENERATOR "ZIP;TGZ")
set(CPACK_SOURCE_PACKAGE_FILE_NAME "jq-${PROJECT_VERSION}-src")
set(CPACK_SOURCE_IGNORE_FILES
    [[/\.git/]]
    [[/build.*/]]
    [[/_CPack_Packages/]]
    [[/\.vagrant/]]
    [[/\.watcom/]]
    [[/\.dos_watcom_matrix/]]
    [[/\.vscode/]]
    [[/\.idea/]]
    [[/__pycache__/]]
    [[/\.pytest_cache/]]
    [[/\.mypy_cache/]]
    [[/\.ruff_cache/]]
    [[/\.DS_Store]]
)
