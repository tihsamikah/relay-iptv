// Small libmpv bridge. All GL calls run on the GtkGLArea thread.
#include <mpv/client.h>
#include <mpv/render_gl.h>
#include <epoxy/gl.h>
#include <epoxy/egl.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
typedef struct {
    mpv_handle *m;
    mpv_render_context *rc;
    atomic_int pending;
} Video;

static void *resolve(void *unused,const char *name) { return (void *)eglGetProcAddress(name); }
static void signal_frame(void *ctx) { atomic_store(&((Video*)ctx)->pending,1); }

Video *video_create(void) {
    Video *v=calloc(1,sizeof *v);
    if(!v)return NULL;
    v->m=mpv_create();
    if(!v->m){free(v);return NULL;}
    const char *opts[][2]={
        {"config","no"},{"vo","libmpv"},{"hwdec","auto-safe"},{"idle","yes"},
        {"cache","yes"},{"cache-on-disk","no"},{"demuxer-seekable-cache","yes"},{"demuxer-donate-buffer","yes"},{"cache-pause-initial","yes"},{"demuxer-max-bytes","256MiB"},
        {"terminal","no"},{"input-default-bindings","no"},{"audio-display","no"},
        {"osd-level","0"},{"keep-open","no"},{"load-scripts","no"}
    };
    for(size_t i=0;i<sizeof(opts)/sizeof(*opts);++i)
        mpv_set_option_string(v->m,opts[i][0],opts[i][1]);
    if(mpv_initialize(v->m)<0)goto bad;
    mpv_opengl_init_params gl={.get_proc_address=resolve};
    mpv_render_param params[]={{MPV_RENDER_PARAM_API_TYPE,MPV_RENDER_API_TYPE_OPENGL},
                               {MPV_RENDER_PARAM_OPENGL_INIT_PARAMS,&gl},{0}};
    if(mpv_render_context_create(&v->rc,v->m,params)<0)goto bad;
    mpv_render_context_set_update_callback(v->rc,signal_frame,v);
    return v;
bad:
    mpv_terminate_destroy(v->m);free(v);return NULL;
}
int video_pending(Video *v) {
    return atomic_exchange(&v->pending,0);
}
int video_render(Video *v) {
    GLint vp[4],fbo;
    glGetIntegerv(GL_VIEWPORT,vp);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&fbo);
    mpv_opengl_fbo out={fbo,vp[2],vp[3],0};
    int flip=1,block=0;
    mpv_render_param p[]={{MPV_RENDER_PARAM_OPENGL_FBO,&out},{MPV_RENDER_PARAM_FLIP_Y,&flip},
                          {MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME,&block},{0}};
    uint64_t updates=mpv_render_context_update(v->rc);
    mpv_render_context_render(v->rc,p);
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glViewport(vp[0],vp[1],vp[2],vp[3]);
    return !!(updates & MPV_RENDER_UPDATE_FRAME);
}
void video_set(Video *v,const char *key,const char *value){
    mpv_set_property_string(v->m,key,value);
}
double video_get(Video *v,const char *key){
    double value=-1;
    if(mpv_get_property(v->m,key,MPV_FORMAT_DOUBLE,&value)<0)return -1;
    return value;
}
int video_load(Video *v,int fd){
    char path[64];
    snprintf(path,sizeof path,"fdclose://%d",fd);
    const char *cmd[]={"loadfile",path,"replace",NULL};
    int r=mpv_command_async(v->m,1,cmd);
    if(r<0)close(fd);
    return r;
}
void video_stop(Video *v){
    const char *cmd[]={"stop",NULL};
    mpv_command_async(v->m,0,cmd);
}
void video_destroy(Video *v){
    mpv_render_context_set_update_callback(v->rc,NULL,NULL);
    mpv_render_context_free(v->rc);
    mpv_terminate_destroy(v->m);
    free(v);
}

/* Copy only the requested display property, then release libmpv's string. */
void video_text(Video *v, const char *property, char *dest, size_t length) {
    char *value=mpv_get_property_string(v->m,property);
    snprintf(dest,length,"%s",value ? value : "");
    mpv_free(value);
}

int video_seek(Video *v,double seconds){
    char position[64];
    snprintf(position,sizeof position,"%.6f",seconds);
    const char *cmd[]={"seek",position,"absolute+exact",NULL};
    return mpv_command_async(v->m,2,cmd);
}
