/* SPDX-License-Identifier: GPL-3.0-or-later */
// Small libmpv bridge. All GL calls run on the GtkGLArea thread.
#include <mpv/client.h>
#include <mpv/render_gl.h>
#include <epoxy/gl.h>
#include <epoxy/egl.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <string.h>
typedef struct {
    mpv_handle *m;
    mpv_render_context *rc;
    atomic_int pending;
} Video;

static void *resolve(void *unused,const char *name) { return (void *)eglGetProcAddress(name); }
/* libmpv may call from a worker. Coalesce notifications into one flag.
 * Only GTK's frame callback may queue a draw on the realised GL area. */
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
        if(mpv_set_option_string(v->m,opts[i][0],opts[i][1])<0 &&
           strcmp(opts[i][0],"cache-on-disk")==0)goto bad;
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
    /* GTK owns the render target. Its framebuffer may be nonzero and the
     * viewport is in device pixels. Restore both before GTK paints overlays. */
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
/* Only expose categories to the UI. Never persist raw player messages. */
int video_faults(Video *v) {
    int flags=0;
    for(int n=0;n<128;n++) {
        mpv_event *e=mpv_wait_event(v->m,0);
        if(e->event_id==MPV_EVENT_NONE)break;
        if(e->event_id!=MPV_EVENT_LOG_MESSAGE)continue;
        mpv_event_log_message *msg=e->data;
        if(msg->log_level<=MPV_LOG_LEVEL_ERROR &&
           (!strcmp(msg->prefix,"vd") || !strcmp(msg->prefix,"ad") ||
            strstr(msg->prefix,"ffmpeg/video") || strstr(msg->prefix,"ffmpeg/audio")))
            flags|=1;
        if(strstr(msg->text,"Invalid audio PTS") || strstr(msg->text,"Invalid video timestamp") ||
           strstr(msg->text,"timestamp discontinuity"))flags|=2;
    }
    return flags;
}
/* Consumes the duplicate read descriptor even on immediate rejection.
 * Once the command is accepted, fdclose:// delegates closure to libmpv.
 * Closing it again in Python could close an unrelated, reused descriptor. */
int video_load(Video *v,int fd){
    mpv_request_log_messages(v->m,"warn");
    video_faults(v);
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
/* Called with the GL area current. Detach callbacks before releasing the
 * render context, then destroy the client and finally its callback data. */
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

/* Queue a dump on the same demuxer used for playback. The async return
 * code does not certify the output file. Recorder checks it separately. */
int video_dump(Video *v,const char *from,const char *until,const char *path){
    const char *cmd[]={"dump-cache",from,until,path,NULL};
    return mpv_command_async(v->m,4,cmd);
}

int video_local(Video *v,const char *path){
    const char *cmd[]={"loadfile",path,"replace",NULL};
    return mpv_command_async(v->m,3,cmd);
}

/* One tiny, downsampled frame for opt-in monitoring. No pixels leave the
 * render thread. Return -1 for unavailable, 0 for black, or a signature. */
int video_signature(void){
    GLint vp[4],read,draw,bound,pack;
    glGetIntegerv(GL_VIEWPORT,vp);
    if(vp[2]<32 || vp[3]<18)return -1;
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING,&read);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&draw);
    glGetIntegerv(GL_RENDERBUFFER_BINDING,&bound);
    glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING,&pack);
    GLuint fbo,rb;
    glGenFramebuffers(1,&fbo);
    glGenRenderbuffers(1,&rb);
    glBindRenderbuffer(GL_RENDERBUFFER,rb);
    glRenderbufferStorage(GL_RENDERBUFFER,GL_RGBA8,32,18);
    glBindFramebuffer(GL_READ_FRAMEBUFFER,draw);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER,fbo);
    glFramebufferRenderbuffer(GL_DRAW_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_RENDERBUFFER,rb);
    glBlitFramebuffer(0,0,vp[2],vp[3],0,0,32,18,GL_COLOR_BUFFER_BIT,GL_NEAREST);
    glBindFramebuffer(GL_READ_FRAMEBUFFER,fbo);
    glBindBuffer(GL_PIXEL_PACK_BUFFER,0);
    GLint row_length,skip_rows,skip_pixels;
    glGetIntegerv(GL_PACK_ROW_LENGTH,&row_length);
    glGetIntegerv(GL_PACK_SKIP_ROWS,&skip_rows);
    glGetIntegerv(GL_PACK_SKIP_PIXELS,&skip_pixels);
    glPixelStorei(GL_PACK_ROW_LENGTH,0);
    glPixelStorei(GL_PACK_SKIP_ROWS,0);
    glPixelStorei(GL_PACK_SKIP_PIXELS,0);
    unsigned char pixels[32*18*4]={0};
    glReadPixels(0,0,32,18,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
    glPixelStorei(GL_PACK_ROW_LENGTH,row_length);
    glPixelStorei(GL_PACK_SKIP_ROWS,skip_rows);
    glPixelStorei(GL_PACK_SKIP_PIXELS,skip_pixels);
    glBindBuffer(GL_PIXEL_PACK_BUFFER,pack);
    glBindRenderbuffer(GL_RENDERBUFFER,bound);
    glBindFramebuffer(GL_READ_FRAMEBUFFER,read);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER,draw);
    glDeleteFramebuffers(1,&fbo);
    glDeleteRenderbuffers(1,&rb);
    unsigned int signature=17,bright=0;
    for(size_t i=0;i<sizeof pixels;i+=4){
        unsigned int y=(pixels[i]+2*pixels[i+1]+pixels[i+2])/4;
        bright+=y>20;
        signature=signature*33+(y/16);
    }
    return bright<3?0:1+(int)(signature&0x3fffffff);
}
