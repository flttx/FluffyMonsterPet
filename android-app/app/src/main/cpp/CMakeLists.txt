cmake_minimum_required(VERSION 3.22)
project(petcoat CXX)
add_library(petcoat SHARED coat.cpp)
target_compile_options(petcoat PRIVATE -std=c++17 -O3 -ffast-math -fno-exceptions -fno-rtti -Wall)
